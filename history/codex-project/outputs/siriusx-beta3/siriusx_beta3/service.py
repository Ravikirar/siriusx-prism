"""Owner-only local runtime using the qualified Beta.2 controls and Gemini profile."""
import asyncio
import json
from dataclasses import replace
from decimal import Decimal
from threading import Event
from time import perf_counter

from siriusx_beta2.errors import BetaError, Code
from siriusx_beta2.qualified_service import QualifiedBetaService
from siriusx_beta2_stage7 import (
    count_only,
    economics_correction,
    prism_gemini38_profile,
)
from siriusx_beta2_stage7.live_policy import LiveReadySupervisor
from siriusx_optimizer.analyzer import AnalysisContext, analyze_request
from siriusx_optimizer.contracts import ProviderPricing
from siriusx_optimizer.enums import PrivacyStatus, QualityStatus, Strategy
from siriusx_optimizer.evaluation import evaluate_representation
from siriusx_optimizer.planner import plan_request
from siriusx_optimizer.plugins import PluginSpec, PluginSupervisor
from siriusx_optimizer.plugins.models import PluginCode, failure
from siriusx_optimizer.strategies import ChunkPermissions, ExecutionContext
from siriusx_optimizer.strategies.base import clone_payload, verify_transform
from siriusx_optimizer.strategy_estimator import StrategyProjection, estimate_strategy
from siriusx_optimizer.tool_integrity import validate_tool_transform

from .adapter import native, validate
from .telemetry import Journal, make
from .worker import duplicate_indices


class OwnerSupervisor(LiveReadySupervisor):
    """Ready-only supervised process; one fixed callback, no arbitrary imports."""
    def call(self, spec, value, **kwargs):
        if type(spec) is not PluginSpec or (spec.module, spec.function) != ('siriusx_beta3.worker', 'transform'):
            raise ValueError('OWNER_CALLBACK_FORBIDDEN')
        if not self.ready():
            return failure(PluginCode.CAPACITY_EXHAUSTED, spec.plugin_type, 0)
        return PluginSupervisor.call(self, spec, value, **kwargs)


class OwnerService(QualifiedBetaService):
    """Normal request ingress; Beta.2 source, spend limits, and policy are unchanged."""
    def __init__(self, directory, *, owner_client_id, provider=None, supervisor=None, provider_key=None):
        self.owner_client_id = owner_client_id
        super().__init__(directory, provider=provider, supervisor=supervisor or OwnerSupervisor(),
                         provider_key=provider_key)
        self.journal = Journal(self.directory / 'metadata-beta3.jsonl')

    def _guard(self, client_id, _case='OWNER'):
        flags = self.controls.check(require_live=True)
        self.parent_ledger.check()
        entries = self.auth._read()  # Same durable verifier store; no synthetic-case permission is reused.
        if client_id != self.owner_client_id or client_id not in entries or entries[client_id]['revoked']:
            raise BetaError(Code.AUTH_REQUIRED, 401)
        if self.breaker.open:
            raise BetaError(Code.UPSTREAM, 503)
        return flags

    @staticmethod
    def _context(original, before, after, bypass=False):
        item = prism_gemini38_profile.registry().get('GEMINI', prism_gemini38_profile.MODEL)
        pricing = ProviderPricing(provider='GEMINI', model=prism_gemini38_profile.MODEL,
            input_cost_per_million=.75, cached_input_cost_per_million=.075,
            output_cost_per_million=3.75)
        features = analyze_request(original, capabilities=item.capabilities,
            policy=prism_gemini38_profile.POLICY,
            context=AnalysisContext(privacy_status=PrivacyStatus.ALLOWED,
                original_route_allowed=True, estimated_output_tokens=512, user_bypass=bypass))
        features = replace(features, original_input_tokens=before, stable_prefix_tokens=0,
            dynamic_tokens=before, cache_eligible=False,
            duplicate_token_estimate=min(features.duplicate_token_estimate, before),
            low_relevance_token_estimate=min(features.low_relevance_token_estimate, before),
            tool_schema_tokens=min(features.tool_schema_tokens, before))
        estimates = ()
        if after is not None:
            estimate = estimate_strategy(features, pricing, item.capabilities, prism_gemini38_profile.POLICY,
                StrategyProjection(strategy=Strategy.DEDUPLICATE, input_tokens=after, output_tokens=512,
                    cacheable_input_tokens=0, cache_hit_probability=0,
                    infrastructure_cost_usd=.0000033, added_latency_ms=100,
                    latency_cost_per_ms_usd=.000001, quality_failure_probability=0,
                    quality_confidence=1))
            estimates = (estimate,)
        decision = plan_request(features, pricing, item.capabilities, prism_gemini38_profile.POLICY, estimates)
        indices = frozenset(duplicate_indices(original.get('retrieved_documents', [])))
        ctx = ExecutionContext(decision=decision, features=features, pricing=pricing,
            capabilities=item.capabilities, policy=prism_gemini38_profile.POLICY,
            destination_route_allowed=True, chunk_permissions=ChunkPermissions(deduplicate_indices=indices))
        return decision, ctx

    async def run_owner(self, request_id, client_id, original, bypass, disconnected):
        self._guard(client_id)
        validate(original)
        if not self._provider_key:
            raise BetaError(Code.UPSTREAM, 503)
        self.ledger.admit(request_id)
        before_native = native(original)
        key = self._provider_key
        endpoint = prism_gemini38_profile.BASE + ':countTokens'
        before_count = await self._native_call(request_id, client_id, 'OWNER', endpoint, 3300,
            lambda: self.provider.count(before_native, key), disconnected)
        if before_count > self.config.maximum_request_tokens:
            raise BetaError(Code.INVALID_REQUEST, 413)
        before = count_only.record_receipt(before_native, before_count, 'LIVE_GEMINI_COUNT_TOKENS')
        cache = economics_correction.classify(before_native, before)
        selected = 'NO_OP'
        reason = Code.CACHE.value
        quality = 'UNKNOWN'
        outgoing = before_native
        forwarded = before_count
        optimization_ms = 0.0
        quote = None
        flags = self._guard(client_id)
        baseline_decision, _ = self._context(original, before_count, None, bypass)
        if baseline_decision.selected_strategy is Strategy.STOP:
            raise BetaError(Code.PRIVACY, 403)
        if bypass or not flags['optimization_enabled']:
            reason = Code.ROLLBACK.value
        elif cache.cache_state.value != 'CACHE_INELIGIBLE' or before_count > 3300:
            reason = Code.CACHE.value
        elif not self.supervisor.ready():
            reason = Code.CAPACITY.value
        else:
            indices = duplicate_indices(original.get('retrieved_documents', []))
            if not indices:
                reason = Code.TOO_SMALL.value
            else:
                candidate = clone_payload(original)
                removed = frozenset(indices)
                candidate['retrieved_documents'] = [doc for i, doc in enumerate(original['retrieved_documents']) if i not in removed]
                candidate_native = native(candidate)
                after_count = await self._native_call(request_id, client_id, 'OWNER', endpoint, 3300,
                    lambda: self.provider.count(candidate_native, key), disconnected)
                after = count_only.record_receipt(candidate_native, after_count, 'LIVE_GEMINI_COUNT_TOKENS')
                preliminary = count_only.qualify(before_native, candidate_native, before, after,
                    added_ms=100, quality='PASS', capacity_ready=self.supervisor.ready())
                decision, ctx = self._context(original, before_count, after_count)
                if (not preliminary['eligible'] or before_count-after_count < self.config.minimum_duplicate_tokens
                        or decision.selected_strategy is not Strategy.DEDUPLICATE):
                    reason = Code.SAVING.value if not preliminary['eligible'] else Code.TOO_SMALL.value
                else:
                    transform_started = perf_counter()
                    cancelled = Event()
                    try:
                        outcome = await self.observe(asyncio.to_thread(self.supervisor.call,
                            PluginSpec(module='siriusx_beta3.worker', function='transform'),
                            {'documents': original['retrieved_documents']}, timeout_ms=500,
                            cancelled=cancelled), disconnected, cancel_worker=cancelled)
                        self._guard(client_id)
                        if not outcome.success or type(outcome.value) is not dict or (
                                outcome.value.get('removed_indices') != indices or
                                outcome.value.get('network_calls') != 0):
                            raise ValueError
                        verify_transform(original, candidate, ctx, Strategy.DEDUPLICATE)
                        if not validate_tool_transform(original, candidate, ctx.tool_protocol):
                            raise ValueError
                        # The exact planned candidate and executed result must
                        # agree, including protected fields, Unicode, schema,
                        # source values and negations. No text escapes evaluation.
                        snapshot = json.dumps(candidate, ensure_ascii=False, sort_keys=True)
                        evaluation = evaluate_representation(snapshot, snapshot, require_json_structure=True)
                        if evaluation.status is not QualityStatus.PASS or native(candidate) != candidate_native:
                            raise ValueError
                        elapsed = (perf_counter()-transform_started)*1000
                        quote = count_only.qualify(before_native, candidate_native, before, after,
                            added_ms=elapsed, quality='PASS', capacity_ready=self.supervisor.ready())
                        if not quote['eligible'] or elapsed > self.config.maximum_added_latency_ms:
                            raise ValueError
                        outgoing, forwarded = candidate_native, after_count
                        selected, reason, quality = 'DEDUPLICATE', Code.ACCEPTED.value, 'PASS'
                        optimization_ms = elapsed
                    except BetaError:
                        raise
                    except Exception:  # noqa: BLE001 - never expose payload/worker exception
                        self._guard(client_id)
                        reason, quote = Code.OPTIMIZER.value, None
        self._guard(client_id)
        suffix = ':streamGenerateContent?alt=sse' if original.get('stream', False) else ':generateContent'
        text, usage, model, _ttft, provider_ms = await self._native_call(request_id, client_id, 'OWNER',
            prism_gemini38_profile.BASE + suffix, forwarded,
            lambda: self.provider.generate(outgoing, key, original.get('stream', False)), disconnected)
        if (usage['promptTokenCount'] != forwarded or
                (selected == 'DEDUPLICATE' and usage['cachedContentTokenCount'] not in (None, 0)) or
                usage['candidatesTokenCount'] + (usage['thoughtsTokenCount'] or 0) > self.config.maximum_output_tokens):
            self.controls.set(shutdown=True)
            raise BetaError(Code.ACCOUNTING, 502)
        if selected == 'DEDUPLICATE' and not text:
            self.controls.set(shutdown=True)
            raise BetaError(Code.QUALITY, 502)
        response_format = original.get('response_format')
        if response_format is not None:
            try:
                parsed = json.loads(text)
                if type(parsed) is not dict:
                    raise ValueError
                schema = (response_format['json_schema']['schema']
                          if response_format['type'] == 'json_schema' else None)
                check = evaluate_representation(text, text, require_json_structure=True,
                    json_schema=schema)
                if check.status is not QualityStatus.PASS:
                    raise ValueError
            except Exception:  # noqa: BLE001 - never expose model output
                self.controls.set(shutdown=True)
                raise BetaError(Code.QUALITY, 502) from None
        rate = self.config.money('input_usd_per_million') / Decimal(1000000)
        cost = Decimal(forwarded)*rate
        gross = Decimal(before_count-forwarded)*rate
        self.journal.write(make(request_id, client_id, strategy=selected, reason_code=reason,
            cache_state=cache.cache_state.value, quality=quality,
            original_tokens=before_count, forwarded_tokens=forwarded,
            output_tokens=usage['candidatesTokenCount'], provider_status=200,
            provider_cost_usd=str(cost), gross_saving_usd=str(gross),
            execution_cost_usd=quote['execution_usd'] if quote else '0',
            modelled_net_saving_usd=quote['modelled_net_usd'] if quote else '0',
            optimization_ms=optimization_ms, provider_ms=provider_ms))
        return text, usage, model, selected
