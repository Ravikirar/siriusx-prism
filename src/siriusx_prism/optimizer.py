"""Exact-duplicate optimization gates, ported from the qualified owner path
(Beta.3 run_owner + Stage 7 economics correction) and parameterized by model.

Policy floors are unchanged from the qualified build:
  * only models whose implicit-cache threshold was qualified (cache state must
    be CACHE_INELIGIBLE from an exact native count; otherwise UNKNOWN => NO_OP)
  * original request at most 3,300 native tokens and below the cache minimum
  * at least 2,000 tokens and 15% removed
  * provider gross saving >= $0.0005 and 5%; modelled net >= $0.00025 and 3%
  * complete local optimization within 500 ms in a supervised worker process
"""
import json
import math
from dataclasses import dataclass, replace
from decimal import ROUND_CEILING, Decimal
from time import monotonic, perf_counter

from siriusx_optimizer.analyzer import AnalysisContext, analyze_request
from siriusx_optimizer.config import default_policy
from siriusx_optimizer.contracts import ProviderCapabilities, ProviderPricing
from siriusx_optimizer.enums import PrivacyStatus, QualityStatus, Strategy
from siriusx_optimizer.evaluation import evaluate_representation
from siriusx_optimizer.planner import plan_request
from siriusx_optimizer.plugins import PluginSpec, PluginSupervisor
from siriusx_optimizer.plugins.models import PluginCode, PluginLimits, failure
from siriusx_optimizer.strategies import ChunkPermissions, ExecutionContext
from siriusx_optimizer.strategies.base import clone_payload, verify_transform
from siriusx_optimizer.strategy_estimator import StrategyProjection, estimate_strategy
from siriusx_optimizer.tool_integrity import validate_tool_transform

from .models import ModelProfile, Price
from .worker import duplicate_indices

MIN_DUPLICATE_TOKENS = 2000
MIN_DUPLICATE_RATIO = Decimal("0.15")
MIN_GROSS_USD = Decimal("0.0005")
MIN_GROSS_PERCENT = Decimal("5")
MIN_NET_USD = Decimal("0.00025")
MIN_NET_PERCENT = Decimal("3")
MAX_ADDED_MS = 500
COHORT_MAX_TOKENS = 3300
EXECUTION_USD_PER_SECOND = Decimal("0.000029")
EXECUTION_REQUEST_FEE_USD = Decimal("0.0000004")
LATENCY_PENALTY_USD_PER_SECOND = Decimal("0.001")
COUNT_RESERVATION_USD = Decimal("0")  # countTokens is not billed (Stage 7 correction)
CALLBACK = ("siriusx_prism.worker", "transform")

REASONS = {
    "ACCEPTED": "Removed exact duplicate context; saving verified by native token counts.",
    "OFF": "Optimization is turned off in Settings.",
    "PAUSED": "Optimization is paused for this model after an accounting mismatch.",
    "NOT_QUALIFIED": "This model is sent as-is; Prism only optimizes qualified models.",
    "NO_DOCUMENTS": "No attached documents, so there was nothing to de-duplicate.",
    "NO_DUPLICATES": "No exact duplicate documents were found.",
    "CACHE_UNKNOWN": "Request is large enough that provider caching may apply, so Prism left it unchanged.",
    "CAPACITY": "The optimizer worker wasn't ready, so the request was sent unchanged.",
    "TOO_SMALL": "The duplicates were too small to save meaningful money.",
    "SAVING": "The saving after costs was below Prism's safety floor.",
    "LATENCY": "Optimization took too long, so the request was sent unchanged.",
    "OPTIMIZER": "Optimization checks didn't pass, so the request was sent unchanged.",
    "PLANNER": "Prism's planner kept the request unchanged.",
}


class ReadyOnlySupervisor(PluginSupervisor):
    """Never waits for worker startup inside a request; one fixed callback."""

    def __init__(self):
        super().__init__(PluginLimits(plugin_max_concurrency=1, plugin_max_queue_depth=0,
                                      plugin_execution_timeout_ms=2000, max_ipc_bytes=8 * 1024 * 1024))

    def ready(self):
        with self._condition:
            return (not self._closed.is_set() and self._inflight == 0
                    and any(worker.process.is_alive() for worker in self._idle))

    def _lease_idle(self, deadline, cancelled):
        with self._condition:
            if self._closed.is_set() or (cancelled and cancelled.is_set()) or monotonic() >= deadline:
                return None
            worker = self._idle.pop(0) if self._idle else None
            self._condition.notify_all()
        if worker is not None and not worker.process.is_alive():
            self._stop_idle(worker)
            return None
        return worker

    def call(self, spec, value, **kwargs):
        if type(spec) is not PluginSpec or (spec.module, spec.function) != CALLBACK:
            raise ValueError("CALLBACK_FORBIDDEN")
        if not self.ready():
            return failure(PluginCode.CAPACITY_EXHAUSTED, spec.plugin_type, 0)
        return super().call(spec, value, **kwargs)

    def warm(self) -> bool:
        try:
            self.startup(warm_workers=1, timeout_seconds=20)
            probe = super().call(PluginSpec(module=CALLBACK[0], function=CALLBACK[1]),
                                 {"documents": []}, timeout_ms=2000)
            if not probe.success:
                return False
            self.startup(warm_workers=1, timeout_seconds=20)
            return self.ready()
        except Exception:  # noqa: BLE001 - no optimization if capacity is unknown
            return False


class NoSupervisor:
    def ready(self):
        return False

    def warm(self):
        return False

    def close(self):
        pass


def cache_state(profile: ModelProfile, native_body: dict, original_tokens: int, has_reference) -> str:
    if (profile.optimization_qualified and profile.cache_minimum_tokens
            and 0 < original_tokens < profile.cache_minimum_tokens
            and original_tokens <= COHORT_MAX_TOKENS and not has_reference(native_body)):
        return "CACHE_INELIGIBLE"
    return "UNKNOWN"


def quote(price: Price, original_tokens: int, forwarded_tokens: int, added_ms: float, max_output: int):
    """Stage 7 marginal economics: identical output reservation on both paths,
    no credit for output or cache savings, worker execution and latency charged."""
    if (type(original_tokens) is not int or type(forwarded_tokens) is not int
            or not 0 < forwarded_tokens <= original_tokens or not math.isfinite(added_ms)
            or not 0 <= added_ms <= 60000):
        raise ValueError("ECONOMICS_INVALID")
    before, after = Decimal(original_tokens), Decimal(forwarded_tokens)
    removed = before - after
    rate = price.input_per_million / 1_000_000
    baseline_input, optimized_input = before * rate, after * rate
    output = Decimal(max_output) * price.output_per_million / 1_000_000
    baseline_total, optimized_provider = baseline_input + output, optimized_input + output
    seconds = Decimal(str(added_ms)) / 1000
    billed = max(Decimal(".1"), (seconds / Decimal(".1")).to_integral_value(rounding=ROUND_CEILING) * Decimal(".1"))
    execution = billed * EXECUTION_USD_PER_SECOND + EXECUTION_REQUEST_FEE_USD
    penalty = seconds * LATENCY_PENALTY_USD_PER_SECOND
    counts = 2 * COUNT_RESERVATION_USD
    gross = baseline_total - optimized_provider
    net = gross - execution - penalty - counts
    percent = net / baseline_total * 100
    monetary = (gross > 0 and gross >= MIN_GROSS_USD and gross / baseline_total * 100 >= MIN_GROSS_PERCENT
                and net > 0 and net >= MIN_NET_USD and percent >= MIN_NET_PERCENT)
    reason = ("LATENCY" if added_ms > MAX_ADDED_MS else
              "TOO_SMALL" if removed < MIN_DUPLICATE_TOKENS or removed / before < MIN_DUPLICATE_RATIO else
              "SAVING" if not monetary else "ACCEPTED")
    return {"accepted": reason == "ACCEPTED", "reason": reason, "gross_usd": gross, "net_usd": net,
            "execution_usd": execution, "net_percent": percent}


def chat_form(request: dict, profile: ModelProfile, documents) -> dict:
    """Chat-completions shape used by the planner and transform verifier."""
    messages = []
    if request.get("system"):
        messages.append({"role": "system", "content": request["system"]})
    messages.append({"role": "user", "content": request["prompt"]})
    form = {"model": profile.model_id, "messages": messages,
            "max_completion_tokens": request["max_output_tokens"]}
    if documents:
        form["retrieved_documents"] = [dict(doc) for doc in documents]
    return form


def _registry_items(profile: ModelProfile, price: Price):
    pricing = ProviderPricing(provider=profile.provider, model=profile.model_id,
                              input_cost_per_million=float(price.input_per_million),
                              cached_input_cost_per_million=float(price.cached_input_per_million),
                              output_cost_per_million=float(price.output_per_million))
    capabilities = ProviderCapabilities(provider=profile.provider, model=profile.model_id,
        context_window=profile.context_window, supports_tools=True, supports_streaming=True,
        supports_prompt_cache=True, cache_minimum_tokens=profile.cache_minimum_tokens or 4096,
        cache_requires_exact_prefix=True, supports_native_compaction=False, supports_vision=False)
    return pricing, capabilities


def _policy():
    return replace(default_policy(), minimum_net_saving_usd=float(MIN_NET_USD),
                   minimum_net_saving_percent=float(MIN_NET_PERCENT), max_added_latency_ms=MAX_ADDED_MS,
                   allow_context_pruning=False, allow_semantic_compression=False,
                   allow_model_routing=False, allow_native_compaction=False)


def plan(original_form, profile, price, before, after, indices, max_output):
    """Run the core planner with native counts. Returns ExecutionContext or None."""
    pricing, capabilities = _registry_items(profile, price)
    policy = _policy()
    features = analyze_request(original_form, capabilities=capabilities, policy=policy,
        context=AnalysisContext(privacy_status=PrivacyStatus.ALLOWED, original_route_allowed=True,
                                estimated_output_tokens=max_output))
    features = replace(features, original_input_tokens=before, stable_prefix_tokens=0,
        dynamic_tokens=before, cache_eligible=False,
        duplicate_token_estimate=min(features.duplicate_token_estimate, before),
        low_relevance_token_estimate=min(features.low_relevance_token_estimate, before),
        tool_schema_tokens=min(features.tool_schema_tokens, before))
    estimate = estimate_strategy(features, pricing, capabilities, policy,
        StrategyProjection(strategy=Strategy.DEDUPLICATE, input_tokens=after, output_tokens=max_output,
            cacheable_input_tokens=0, cache_hit_probability=0, infrastructure_cost_usd=.0000033,
            added_latency_ms=100, latency_cost_per_ms_usd=.000001, quality_failure_probability=0,
            quality_confidence=1))
    decision = plan_request(features, pricing, capabilities, policy, (estimate,))
    if decision.selected_strategy is not Strategy.DEDUPLICATE:
        return None
    return ExecutionContext(decision=decision, features=features, pricing=pricing,
        capabilities=capabilities, policy=policy, destination_route_allowed=True,
        chunk_permissions=ChunkPermissions(deduplicate_indices=frozenset(indices)))


def candidate_documents(documents, indices):
    removed = frozenset(indices)
    return [doc for i, doc in enumerate(documents) if i not in removed]


def execute(supervisor, original_form, candidate_form, ctx, indices, started):
    """Supervised transform + independent verification. Returns elapsed ms or raises."""
    remaining = MAX_ADDED_MS - (perf_counter() - started) * 1000
    if remaining <= 0 or not supervisor.ready():
        raise TimeoutError
    outcome = supervisor.call(PluginSpec(module=CALLBACK[0], function=CALLBACK[1]),
                              {"documents": original_form.get("retrieved_documents", [])},
                              timeout_ms=remaining)
    if (not outcome.success or type(outcome.value) is not dict
            or outcome.value.get("removed_indices") != list(indices)
            or outcome.value.get("network_calls") != 0):
        raise ValueError
    verify_transform(original_form, candidate_form, ctx, Strategy.DEDUPLICATE)
    if not validate_tool_transform(original_form, candidate_form, ctx.tool_protocol):
        raise ValueError
    snapshot = json.dumps(candidate_form, ensure_ascii=False, sort_keys=True)
    if evaluate_representation(snapshot, snapshot, require_json_structure=True).status is not QualityStatus.PASS:
        raise ValueError
    elapsed = (perf_counter() - started) * 1000
    if elapsed > MAX_ADDED_MS:
        raise TimeoutError
    return elapsed


__all__ = ["ReadyOnlySupervisor", "NoSupervisor", "cache_state", "quote", "chat_form", "plan",
           "candidate_documents", "execute", "duplicate_indices", "clone_payload", "REASONS"]
