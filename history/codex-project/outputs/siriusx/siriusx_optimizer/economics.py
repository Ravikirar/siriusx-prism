"""Metadata-only economic estimates. No routing, fallback, or telemetry execution."""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, localcontext
from typing import Iterable
from dataclasses import fields
from .numeric import sane_number, MAX_MONEY, MAX_LATENCY_MS, NumericBoundsError

from .contracts import LOSSY_STRATEGIES, PlannerPolicy, RequestFeatures
from .enums import PrivacyStatus, QualityStatus, ReasonCode, Strategy
from .pricing import ExpectedTokenCost, TokenUsage, ZERO, decimal_value, identifier
from .provider_registry import ProviderRegistry


@dataclass(frozen=True, slots=True, kw_only=True)
class StrategyCostInput:
    candidate_id: str
    strategy: Strategy
    provider: str
    model: str
    usage: TokenUsage
    compressor_model_cost_usd: Decimal = ZERO
    infrastructure_cost_estimate_usd: Decimal = ZERO
    estimated_added_latency_ms: Decimal = ZERO
    estimated_failure_probability: Decimal | None = None
    quality_confidence: Decimal | None = None
    quality_status: QualityStatus = QualityStatus.UNKNOWN
    privacy_status: PrivacyStatus = PrivacyStatus.UNKNOWN
    destination_route_allowed: bool = False

    def __post_init__(self) -> None:
        for name in ("candidate_id", "provider", "model"):
            identifier(getattr(self, name), name)
        if not isinstance(self.strategy, Strategy) or self.strategy is Strategy.STOP:
            raise ValueError("A billable candidate strategy is required; STOP is not billable")
        if not isinstance(self.usage, TokenUsage):
            raise TypeError("TokenUsage required")
        for name in ("quality_status", "privacy_status"):
            required = QualityStatus if name == "quality_status" else PrivacyStatus
            if not isinstance(getattr(self, name), required):
                raise TypeError(f"{name}: enum required")
        if type(self.destination_route_allowed) is not bool:
            raise TypeError("destination_route_allowed: boolean required")
        for name in ("compressor_model_cost_usd", "infrastructure_cost_estimate_usd", "estimated_added_latency_ms"):
            object.__setattr__(self, name, decimal_value(getattr(self, name), name))
        for name in ("estimated_failure_probability", "quality_confidence"):
            value = getattr(self, name)
            if value is not None:
                object.__setattr__(self, name, decimal_value(value, name, maximum=Decimal(1)))


@dataclass(frozen=True, slots=True, kw_only=True)
class EconomicEstimate:
    candidate_id: str
    strategy: Strategy
    baseline_expected_total_cost: Decimal
    optimized_target_model_cost: Decimal
    compressor_model_cost: Decimal
    infrastructure_cost_estimate: Decimal
    latency_penalty_usd: Decimal
    expected_quality_loss_usd: Decimal | None
    optimized_expected_total_cost: Decimal | None
    cache_discount_destroyed_usd: Decimal
    expected_net_value_usd: Decimal | None
    expected_net_value_percent: Decimal | None
    estimated_added_latency_ms: Decimal
    economically_eligible: bool
    hard_gates_passed: bool
    rejection_reasons: tuple[ReasonCode, ...]

    @property
    def eligible(self) -> bool:
        return self.economically_eligible and self.hard_gates_passed


def baseline_cost(features: RequestFeatures, registry: ProviderRegistry) -> ExpectedTokenCost:
    return registry.quote(features.provider, features.target_model, TokenUsage(
        input_tokens=features.original_input_tokens, output_tokens=features.estimated_output_tokens,
        cacheable_input_tokens=features.stable_prefix_tokens if features.cache_eligible else 0,
        cache_hit_probability=features.estimated_cache_hit_probability if features.cache_eligible else ZERO))


def _evaluate_economics(features: RequestFeatures, candidate: StrategyCostInput, policy: PlannerPolicy,
                       registry: ProviderRegistry, *, latency_cost_per_ms_usd: Decimal = ZERO,
                       baseline_infrastructure_cost_usd: Decimal = ZERO) -> EconomicEstimate:
    """Compare total expected costs; cache loss is a diagnostic, never a surcharge.

    Unknown failure probability produces unknown total/net value and cannot win.
    Eligibility is separate from execution; this function cannot grant forwarding.
    """
    latency_rate = decimal_value(latency_cost_per_ms_usd, "latency_cost_per_ms_usd")
    baseline_infra = decimal_value(baseline_infrastructure_cost_usd, "baseline_infrastructure_cost_usd")
    original_identity = (features.provider, features.target_model)
    candidate_identity = (candidate.provider, candidate.model)
    if candidate.strategy in {Strategy.NO_OP, Strategy.RAW_FORWARD}:
        original_usage = TokenUsage(input_tokens=features.original_input_tokens,
            output_tokens=features.estimated_output_tokens,
            cacheable_input_tokens=features.stable_prefix_tokens if features.cache_eligible else 0,
            cache_hit_probability=features.estimated_cache_hit_probability if features.cache_eligible else ZERO)
        if candidate_identity != original_identity or candidate.usage != original_usage:
            raise ValueError("NO_OP and RAW_FORWARD must preserve original route and usage")
    baseline = baseline_cost(features, registry)
    optimized = registry.quote(candidate.provider, candidate.model, candidate.usage)
    caps = registry.get(candidate.provider, candidate.model).capabilities
    hard_reasons = []
    if features.privacy_status is not PrivacyStatus.ALLOWED or candidate.privacy_status is not PrivacyStatus.ALLOWED:
        hard_reasons.append(ReasonCode.PRIVACY_POLICY_BLOCKED)
    if not candidate.destination_route_allowed or (candidate_identity == original_identity and not features.original_route_allowed):
        hard_reasons.append(ReasonCode.PROVIDER_ROUTE_FORBIDDEN)
    if candidate.strategy in {Strategy.NO_OP, Strategy.RAW_FORWARD} and (
        not features.original_route_allowed or (candidate.provider, candidate.model) != (features.provider, features.target_model)):
        hard_reasons.append(ReasonCode.RAW_ROUTE_FORBIDDEN)
    if candidate.strategy in LOSSY_STRATEGIES:
        if candidate.quality_confidence is None or candidate.quality_status is QualityStatus.UNKNOWN or candidate.estimated_failure_probability is None:
            hard_reasons.append(ReasonCode.QUALITY_UNKNOWN)
        elif candidate.quality_status is not QualityStatus.PASS or candidate.quality_confidence < decimal_value(policy.minimum_quality_confidence, "minimum_quality_confidence"):
            hard_reasons.append(ReasonCode.QUALITY_BELOW_FLOOR)
    # Permission restrictions are eligibility only; frozen fallback contracts are untouched.
    policy_allowed = not (
        candidate.strategy is Strategy.SEMANTIC_COMPRESSION and not (policy.allow_semantic_compression and features.semantic_compression_allowed)
        or candidate.strategy is Strategy.MODEL_ROUTE and not (policy.allow_model_routing and features.model_routing_allowed)
        or candidate.strategy is Strategy.NATIVE_COMPACTION and not (policy.allow_native_compaction and features.native_compaction_available and caps.supports_native_compaction))
    if features.user_bypass and candidate.strategy not in {Strategy.NO_OP, Strategy.RAW_FORWARD}:
        hard_reasons.append(ReasonCode.USER_BYPASS_REQUESTED)
    if not policy_allowed:
        hard_reasons.append(ReasonCode.PROVIDER_ROUTE_FORBIDDEN)
    economic_reasons = []
    with localcontext() as ctx:
        ctx.prec = 50
        baseline_total = baseline.total_cost + baseline_infra
        latency_penalty = candidate.estimated_added_latency_ms * latency_rate
        quality_loss = None if candidate.estimated_failure_probability is None else candidate.estimated_failure_probability * decimal_value(policy.quality_failure_cost_usd, "quality_failure_cost_usd")
        total = None if quality_loss is None else optimized.total_cost + candidate.compressor_model_cost_usd + candidate.infrastructure_cost_estimate_usd + latency_penalty + quality_loss
        net = None if total is None else baseline_total - total
        # Zero-baseline, zero-cost has no saving; a positive candidate cost has undefined percentage.
        percent = None if net is None or (baseline_total == ZERO and total != ZERO) else (ZERO if baseline_total == ZERO else net / baseline_total * Decimal(100))
        if net is None:
            economic_reasons.append(ReasonCode.QUALITY_UNKNOWN)
        elif net < ZERO:
            economic_reasons.append(ReasonCode.NET_VALUE_NEGATIVE)
        elif net < decimal_value(policy.minimum_net_saving_usd, "minimum_net_saving_usd"):
            economic_reasons.append(ReasonCode.NET_VALUE_BELOW_MARGIN)
        if percent is None or percent < decimal_value(policy.minimum_net_saving_percent, "minimum_net_saving_percent"):
            economic_reasons.append(ReasonCode.NET_VALUE_BELOW_MARGIN)
        if candidate.estimated_added_latency_ms > decimal_value(policy.max_added_latency_ms, "max_added_latency_ms"):
            economic_reasons.append(ReasonCode.LATENCY_BUDGET_EXCEEDED)
        destroyed = max(ZERO, max(ZERO, baseline.cache_discount_usd) - max(ZERO, optimized.cache_discount_usd))
        return EconomicEstimate(candidate_id=candidate.candidate_id, strategy=candidate.strategy,
            baseline_expected_total_cost=baseline_total, optimized_target_model_cost=optimized.total_cost,
            compressor_model_cost=candidate.compressor_model_cost_usd,
            infrastructure_cost_estimate=candidate.infrastructure_cost_estimate_usd,
            latency_penalty_usd=latency_penalty, expected_quality_loss_usd=quality_loss,
            optimized_expected_total_cost=total, cache_discount_destroyed_usd=destroyed,
            expected_net_value_usd=net, expected_net_value_percent=percent,
            estimated_added_latency_ms=candidate.estimated_added_latency_ms,
            economically_eligible=not economic_reasons, hard_gates_passed=not hard_reasons,
            rejection_reasons=tuple(dict.fromkeys(hard_reasons + economic_reasons)))


def evaluate_economics(features, candidate, policy, registry, *, latency_cost_per_ms_usd=ZERO,
        baseline_infrastructure_cost_usd=ZERO):
    def invalid():
        return EconomicEstimate(candidate_id=candidate.candidate_id, strategy=candidate.strategy,
            baseline_expected_total_cost=ZERO, optimized_target_model_cost=ZERO, compressor_model_cost=ZERO,
            infrastructure_cost_estimate=ZERO, latency_penalty_usd=ZERO, expected_quality_loss_usd=None,
            optimized_expected_total_cost=None, cache_discount_destroyed_usd=ZERO, expected_net_value_usd=None,
            expected_net_value_percent=None, estimated_added_latency_ms=ZERO, economically_eligible=False,
            hard_gates_passed=False, rejection_reasons=(ReasonCode.INVALID_ESTIMATE,))
    if type(features) is not RequestFeatures or type(candidate) is not StrategyCostInput or type(policy) is not PlannerPolicy:
        raise TypeError("Typed economic metadata required")
    try:
        features.__post_init__(); candidate.__post_init__(); candidate.usage.__post_init__(); policy.__post_init__()
        sane_number(candidate.estimated_added_latency_ms, minimum=0, maximum=MAX_LATENCY_MS)
        decimal_value(latency_cost_per_ms_usd, "latency rate")
        decimal_value(baseline_infrastructure_cost_usd, "infrastructure cost")
    except (TypeError, ValueError, ArithmeticError):
        return invalid()
    try:
        result = _evaluate_economics(features, candidate, policy, registry, latency_cost_per_ms_usd=latency_cost_per_ms_usd,
            baseline_infrastructure_cost_usd=baseline_infrastructure_cost_usd)
        for item in fields(result):
            value = getattr(result, item.name)
            if type(value) is Decimal:
                sane_number(value, maximum=MAX_MONEY, minimum=-MAX_MONEY)
        return result
    except (NumericBoundsError, ArithmeticError):
        return invalid()


def select_best_strategy(features: RequestFeatures, candidates: Iterable[StrategyCostInput],
                         policy: PlannerPolicy, registry: ProviderRegistry, **cost_options: Decimal) -> EconomicEstimate | None:
    """Rank eligible estimates; return None when none offers positive net value.

    None does not authorize raw forwarding. The future planner applies the frozen
    privacy/fallback contracts. Equal values prefer lower latency then candidate ID.
    """
    estimates = []
    ids = set()
    for candidate in candidates:
        if candidate.candidate_id in ids:
            raise ValueError("Duplicate candidate_id")
        ids.add(candidate.candidate_id)
        result = evaluate_economics(features, candidate, policy, registry, **cost_options)
        if result.eligible and result.expected_net_value_usd is not None and result.expected_net_value_usd > ZERO:
            estimates.append(result)
    # Compare Decimal values directly: unary negation would round to the caller's
    # ambient decimal precision and could turn distinct high-precision values into ties.
    estimates.sort(key=lambda e: (e.estimated_added_latency_ms, e.candidate_id))
    return max(estimates, key=lambda e: e.expected_net_value_usd, default=None)
