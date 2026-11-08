"""Pure metadata request planner; no raw inputs, callbacks, I/O, or global state."""
from __future__ import annotations

from dataclasses import replace
from decimal import Decimal, localcontext
from types import MappingProxyType
from typing import cast

from .contracts import LOSSY_STRATEGIES, PlannerDecision, PlannerPolicy, ProviderCapabilities, ProviderPricing, RequestFeatures, StrategyEstimate
from .enums import CacheImpact, FallbackAction, PrivacyStatus, QualityStatus, ReasonCode, Strategy
from .pricing import ZERO, decimal_value
from .strategy_estimator import original_cost

OPTIMIZATIONS = frozenset({Strategy.CACHE_ALIGN, Strategy.DEDUPLICATE, Strategy.PRUNE_CONTEXT,
    Strategy.NATIVE_COMPACTION, Strategy.SEMANTIC_COMPRESSION, Strategy.MODEL_ROUTE})
SUCCESS_REASONS = MappingProxyType({
    Strategy.CACHE_ALIGN: ReasonCode.CACHE_MORE_ECONOMICAL,
    Strategy.DEDUPLICATE: ReasonCode.DUPLICATE_CONTEXT_FOUND,
    Strategy.PRUNE_CONTEXT: ReasonCode.LOW_RELEVANCE_CONTEXT_FOUND,
    Strategy.NATIVE_COMPACTION: ReasonCode.NATIVE_COMPACTION_PREFERRED,
    Strategy.SEMANTIC_COMPRESSION: ReasonCode.SEMANTIC_COMPRESSION_PROFITABLE,
    Strategy.MODEL_ROUTE: ReasonCode.CHEAPER_MODEL_ROUTE_PROFITABLE,
})
FAILURES = frozenset({ReasonCode.OPTIMIZER_FAILED, ReasonCode.COMPRESSOR_FAILED,
    ReasonCode.EVALUATOR_FAILED, ReasonCode.QUALITY_BELOW_FLOOR,
    ReasonCode.PRIVACY_POLICY_BLOCKED, ReasonCode.PROVIDER_ROUTE_FORBIDDEN})


def _validate_inputs(features, pricing, capabilities, policy, candidates) -> tuple[StrategyEstimate, ...]:
    for value, required in ((features, RequestFeatures), (pricing, ProviderPricing),
                            (capabilities, ProviderCapabilities), (policy, PlannerPolicy)):
        if not isinstance(value, required):
            raise TypeError("Planner accepts typed metadata contracts only")
    if not isinstance(candidates, (tuple, list)) or not all(isinstance(c, StrategyEstimate) for c in candidates):
        raise TypeError("Candidates must be StrategyEstimate values")
    return tuple(candidates)


def _decision(features: RequestFeatures, policy: PlannerPolicy, *, strategy: Strategy, reason: ReasonCode,
              baseline: Decimal | None = None, considered: tuple[StrategyEstimate, ...] = (),
              selected: StrategyEstimate | None = None, explanation: tuple[ReasonCode, ...] = ()) -> PlannerDecision:
    route_permitted = features.privacy_status is PrivacyStatus.ALLOWED and features.original_route_allowed
    quoted_baseline = baseline if baseline is not None else ZERO
    forwarding_raw = strategy in {Strategy.NO_OP, Strategy.RAW_FORWARD}
    raw_permitted = strategy is not Strategy.STOP and route_permitted and (forwarding_raw or policy.raw_fallback_allowed)
    fallback = (FallbackAction.STOP if strategy is Strategy.STOP else
        FallbackAction.RAW_FORWARD if strategy is Strategy.RAW_FORWARD or raw_permitted and not forwarding_raw else FallbackAction.NONE)
    return PlannerDecision(selected_strategy=strategy, reason_code=reason,
        target_model=selected.target_model if selected is not None and selected.target_model is not None else features.target_model,
        expected_net_value_usd=float(cast(float, selected.expected_net_value_usd)) if selected is not None else 0.0,
        expected_cost_before_usd=float(quoted_baseline),
        expected_cost_after_usd=float(cast(float, selected.estimated_total_cost_usd)) if selected is not None else (0.0 if strategy is Strategy.STOP else float(quoted_baseline)),
        expected_added_latency_ms=selected.estimated_added_latency_ms if selected is not None else 0.0,
        quality_risk=selected.estimated_quality_failure_probability if selected is not None else None,
        cache_impact=selected.cache_impact if selected is not None else (CacheImpact.PRESERVED if forwarding_raw and features.cache_eligible else CacheImpact.NOT_APPLICABLE),
        fallback_action=fallback, raw_forward_permitted=raw_permitted, considered_strategies=considered,
        explanation=tuple(dict.fromkeys((reason,) + explanation)), privacy_status=features.privacy_status,
        original_route_allowed=features.original_route_allowed, destination_route_allowed=strategy is not Strategy.STOP,
        quality_status=QualityStatus.PASS if selected is not None else QualityStatus.UNKNOWN,
        quality_confidence=selected.confidence if selected is not None else None,
        minimum_quality_confidence=policy.minimum_quality_confidence,
        target_provider=selected.target_provider if selected is not None and selected.target_provider is not None else features.provider,
        cost_estimates_available=baseline is not None)


def _privacy_gate(features: RequestFeatures, policy: PlannerPolicy,
                  candidates: tuple[StrategyEstimate, ...]) -> PlannerDecision | None:
    if features.privacy_status is not PrivacyStatus.ALLOWED:
        return _decision(features, policy, strategy=Strategy.STOP, reason=ReasonCode.PRIVACY_POLICY_BLOCKED, considered=candidates)
    if not features.original_route_allowed or any(c.destination_route_allowed is False for c in candidates):
        return _decision(features, policy, strategy=Strategy.STOP, reason=ReasonCode.PROVIDER_ROUTE_FORBIDDEN, considered=candidates)
    return None


def _failure(features, policy, reason, baseline=None, considered=()) -> PlannerDecision:
    permitted = policy.permits_raw_fallback(features)
    if reason in {ReasonCode.PRIVACY_POLICY_BLOCKED, ReasonCode.PROVIDER_ROUTE_FORBIDDEN}:
        permitted = False
    if reason is ReasonCode.OPTIMIZER_FAILED and not policy.fail_open_on_optimizer_error:
        permitted = False
    return _decision(features, policy, strategy=Strategy.RAW_FORWARD if permitted else Strategy.STOP,
        reason=reason, baseline=baseline, considered=considered)


def fallback_decision(features: RequestFeatures, pricing: ProviderPricing, capabilities: ProviderCapabilities,
                      policy: PlannerPolicy, reason: ReasonCode) -> PlannerDecision:
    """Typed failure handling; accept a fixed reason code, never an exception object."""
    _validate_inputs(features, pricing, capabilities, policy, ())
    if not isinstance(reason, ReasonCode) or reason not in FAILURES:
        raise ValueError("Supported failure reason code required")
    blocked = _privacy_gate(features, policy, ())
    if blocked is not None:
        return blocked
    if features.original_input_tokens + features.estimated_output_tokens > capabilities.context_window:
        return _decision(features, policy, strategy=Strategy.STOP, reason=ReasonCode.TOKEN_LIMIT_EXCEEDED)
    try:
        baseline = original_cost(features, pricing, capabilities).total_cost
    except Exception:
        baseline = None
    return _failure(features, policy, reason, baseline)


def _restriction(features, caps, policy, candidate) -> ReasonCode | None:
    strategy = candidate.strategy
    if strategy not in OPTIMIZATIONS:
        return ReasonCode.POLICY_RESTRICTED
    if strategy is Strategy.PRUNE_CONTEXT and not policy.allow_context_pruning:
        return ReasonCode.POLICY_RESTRICTED
    if strategy is Strategy.SEMANTIC_COMPRESSION and not (policy.allow_semantic_compression and features.semantic_compression_allowed):
        return ReasonCode.POLICY_RESTRICTED
    if strategy is Strategy.MODEL_ROUTE and not (policy.allow_model_routing and features.model_routing_allowed):
        return ReasonCode.POLICY_RESTRICTED
    if strategy is Strategy.NATIVE_COMPACTION and not policy.allow_native_compaction:
        return ReasonCode.POLICY_RESTRICTED
    lossy = strategy in LOSSY_STRATEGIES and not candidate.native_compaction_lossless
    if features.high_stakes and lossy and not policy.allow_high_stakes_lossy_optimization:
        return ReasonCode.POLICY_RESTRICTED
    if strategy is Strategy.NATIVE_COMPACTION and not (features.native_compaction_available and caps.supports_native_compaction):
        return ReasonCode.CAPABILITY_UNAVAILABLE
    if strategy is Strategy.CACHE_ALIGN and not (features.cache_eligible and caps.supports_prompt_cache and features.stable_prefix_tokens >= caps.cache_minimum_tokens):
        return ReasonCode.CAPABILITY_UNAVAILABLE
    destination = (candidate.target_provider or features.provider, candidate.target_model or features.target_model)
    original = (features.provider, features.target_model)
    if destination != original:
        if strategy is not Strategy.MODEL_ROUTE:
            return ReasonCode.POLICY_RESTRICTED
        if candidate.destination_route_allowed is not True:
            return ReasonCode.PROVIDER_ROUTE_FORBIDDEN
        if candidate.destination_context_window is None:
            return ReasonCode.CAPABILITY_UNAVAILABLE
    if strategy is Strategy.MODEL_ROUTE and destination == original:
        return ReasonCode.POLICY_RESTRICTED
    input_tokens = candidate.estimated_input_tokens if candidate.estimated_input_tokens is not None else features.original_input_tokens-candidate.expected_token_reduction
    output_tokens = candidate.estimated_output_tokens if candidate.estimated_output_tokens is not None else features.estimated_output_tokens
    limit = candidate.destination_context_window if destination != original else caps.context_window
    if input_tokens < 0 or input_tokens + output_tokens > limit:
        return ReasonCode.TOKEN_LIMIT_EXCEEDED
    return None


def _plan(features, pricing, caps, policy, candidates) -> PlannerDecision:
    baseline = original_cost(features, pricing, caps).total_cost
    if features.original_input_tokens + features.estimated_output_tokens > caps.context_window:
        return _decision(features, policy, strategy=Strategy.STOP, reason=ReasonCode.TOKEN_LIMIT_EXCEEDED, baseline=baseline, considered=candidates)
    considered, eligible, rejected = [], [], []
    quality_failures = False
    with localcontext() as ctx:
        ctx.prec = 50
        for candidate in candidates:
            if candidate.invalid_estimate:
                considered.append(candidate)
                rejected.append(ReasonCode.INVALID_ESTIMATE)
                continue
            candidate.__post_init__()
            risk = candidate.estimated_quality_failure_probability
            loss = None if risk is None else decimal_value(risk, "failure probability") * decimal_value(policy.quality_failure_cost_usd, "failure cost")
            total = None if loss is None else (decimal_value(candidate.estimated_target_cost, "target cost") + decimal_value(candidate.estimated_compressor_cost, "compressor cost") + decimal_value(candidate.estimated_infrastructure_cost_usd, "infrastructure cost") + decimal_value(candidate.estimated_latency_penalty_usd, "latency penalty") + loss)
            net = None if total is None else baseline-total
            normalized = replace(candidate, expected_quality_loss_usd=None if loss is None else float(loss),
                estimated_total_cost_usd=None if total is None else float(total), expected_net_value_usd=None if net is None else float(net))
            considered.append(normalized)
            restriction = _restriction(features, caps, policy, normalized)
            if restriction:
                rejected.append(restriction)
                continue
            if candidate.strategy in LOSSY_STRATEGIES:
                if risk is None:
                    rejected.append(ReasonCode.QUALITY_UNKNOWN)
                    continue
                if candidate.confidence < policy.minimum_quality_confidence:
                    rejected.append(ReasonCode.QUALITY_BELOW_FLOOR)
                    quality_failures = True
                    continue
            if net is None:
                rejected.append(ReasonCode.QUALITY_UNKNOWN)
                continue
            if candidate.estimated_added_latency_ms > policy.max_added_latency_ms:
                rejected.append(ReasonCode.LATENCY_BUDGET_EXCEEDED)
                continue
            percent = ZERO if baseline == ZERO else net / baseline * Decimal(100)
            if net <= ZERO:
                rejected.append(ReasonCode.COMPRESSION_COST_EXCEEDS_SAVING if candidate.estimated_compressor_cost and candidate.strategy is Strategy.SEMANTIC_COMPRESSION else ReasonCode.NET_VALUE_NEGATIVE)
                continue
            if net < decimal_value(policy.minimum_net_saving_usd, "minimum saving") or percent < decimal_value(policy.minimum_net_saving_percent, "minimum percentage"):
                rejected.append(ReasonCode.NET_VALUE_BELOW_MARGIN)
                continue
            eligible.append((net, normalized))
    all_considered = tuple(considered)
    if eligible:
        eligible.sort(key=lambda item: (item[1].estimated_added_latency_ms,
            item[1].estimated_quality_failure_probability if item[1].estimated_quality_failure_probability is not None else 1.0,
            item[1].strategy.value, item[1].target_provider or features.provider,
            item[1].target_model or features.target_model, item[1].to_json()))
        selected = max(eligible, key=lambda item: item[0])[1]
        reason = SUCCESS_REASONS[selected.strategy]
        return _decision(features, policy, strategy=selected.strategy, reason=reason, baseline=baseline,
            selected=selected, considered=all_considered, explanation=tuple(rejected))
    if quality_failures:
        return _failure(features, policy, ReasonCode.QUALITY_BELOW_FLOOR, baseline, all_considered)
    return _decision(features, policy, strategy=Strategy.NO_OP, reason=ReasonCode.NO_MEANINGFUL_SAVING,
        baseline=baseline, considered=all_considered, explanation=tuple(rejected))


def plan_request(features: RequestFeatures, pricing: ProviderPricing, capabilities: ProviderCapabilities,
                 policy: PlannerPolicy, candidates: tuple[StrategyEstimate, ...] = ()) -> PlannerDecision:
    """Pure five-input planner. Privacy wins before bypass, arithmetic, and failures.

    Net value is recomputed from total components; cache_discount_destroyed_usd
    is a diagnostic only. Unknown quality never becomes a fictitious zero risk.
    """
    estimates = _validate_inputs(features, pricing, capabilities, policy, candidates)
    blocked = _privacy_gate(features, policy, estimates)
    if blocked is not None:
        return blocked
    if features.user_bypass:
        if features.original_input_tokens + features.estimated_output_tokens > capabilities.context_window:
            return _decision(features, policy, strategy=Strategy.STOP, reason=ReasonCode.TOKEN_LIMIT_EXCEEDED, considered=estimates)
        try:
            baseline = original_cost(features, pricing, capabilities).total_cost
        except Exception:
            baseline = None
        return _decision(features, policy, strategy=Strategy.RAW_FORWARD, reason=ReasonCode.USER_BYPASS_REQUESTED, baseline=baseline, considered=estimates)
    result = None
    try:
        for value in (features, pricing, capabilities, policy):
            value.__post_init__()
        result = _plan(features, pricing, capabilities, policy, estimates)
    except Exception:
        # No exception messages, payloads, or tracebacks enter the decision.
        result = _failure(features, policy, ReasonCode.OPTIMIZER_FAILED, considered=estimates)
    return result
