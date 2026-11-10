"""Pure metadata projections to estimates. Never invent compression/quality rates."""
from __future__ import annotations

from dataclasses import dataclass
from decimal import localcontext

from .contracts import Contract, PlannerPolicy, ProviderCapabilities, ProviderPricing, RequestFeatures, StrategyEstimate
from .enums import CacheImpact, Strategy
from .pricing import ExpectedTokenCost, TokenUsage, ZERO, decimal_value, expected_token_cost
from .numeric import NumericBoundsError


@dataclass(frozen=True, slots=True, kw_only=True)
class StrategyProjection(Contract):
    """Caller-supplied derived estimates only; quality is unknown by default."""
    strategy: Strategy
    input_tokens: int
    output_tokens: int
    cacheable_input_tokens: int = 0
    cache_hit_probability: float = 0.0
    compressor_cost_usd: float = 0.0
    infrastructure_cost_usd: float = 0.0
    added_latency_ms: float = 0.0
    latency_cost_per_ms_usd: float = 0.0
    quality_failure_probability: float | None = None
    quality_confidence: float = 0.0
    destination_route_allowed: bool | None = None
    native_compaction_lossless: bool = False

    def __post_init__(self) -> None:
        Contract.__post_init__(self)
        if self.strategy in {Strategy.STOP, Strategy.RAW_FORWARD}:
            raise ValueError("Control actions are not optimization projections")
        if self.cacheable_input_tokens > self.input_tokens:
            raise ValueError("Cacheable input exceeds input")
        if self.native_compaction_lossless and self.strategy is not Strategy.NATIVE_COMPACTION:
            raise ValueError("Lossless flag requires native compaction")


def quote_metadata(pricing: ProviderPricing, capabilities: ProviderCapabilities, usage: TokenUsage) -> ExpectedTokenCost:
    if (pricing.provider, pricing.model) != (capabilities.provider, capabilities.model):
        raise ValueError("Pricing/capability identity mismatch")
    if not capabilities.supports_prompt_cache or usage.cacheable_input_tokens < capabilities.cache_minimum_tokens:
        usage = TokenUsage(input_tokens=usage.input_tokens, output_tokens=usage.output_tokens)
    return expected_token_cost(pricing, usage)


def original_cost(features: RequestFeatures, pricing: ProviderPricing,
                  capabilities: ProviderCapabilities) -> ExpectedTokenCost:
    if (features.provider, features.target_model) != (pricing.provider, pricing.model):
        raise ValueError("Request/pricing identity mismatch")
    return quote_metadata(pricing, capabilities, TokenUsage(input_tokens=features.original_input_tokens,
        output_tokens=features.estimated_output_tokens,
        cacheable_input_tokens=features.stable_prefix_tokens if features.cache_eligible else 0,
        cache_hit_probability=features.estimated_cache_hit_probability if features.cache_eligible else ZERO))


def _estimate_strategy(features: RequestFeatures, pricing: ProviderPricing, capabilities: ProviderCapabilities,
                      policy: PlannerPolicy, projection: StrategyProjection, *,
                      target_pricing: ProviderPricing | None = None,
                      target_capabilities: ProviderCapabilities | None = None) -> StrategyEstimate:
    """Compute all costs from explicit projections; no payload or provider access.

    A model route requires destination pricing and capabilities. Failure probability
    stays unknown unless explicitly supplied; exact duplicate counts do not prove
    output quality. Cache loss is explanatory and is not charged a second time.
    """
    if not isinstance(features, RequestFeatures) or not isinstance(pricing, ProviderPricing) or not isinstance(capabilities, ProviderCapabilities) or not isinstance(policy, PlannerPolicy) or not isinstance(projection, StrategyProjection):
        raise TypeError("Typed metadata contracts required")
    if (target_pricing is None) != (target_capabilities is None):
        raise ValueError("Destination pricing and capabilities must be supplied together")
    if target_pricing is not None and (not isinstance(target_pricing, ProviderPricing) or not isinstance(target_capabilities, ProviderCapabilities)):
        raise TypeError("Typed destination metadata required")
    if projection.strategy is Strategy.MODEL_ROUTE and target_pricing is None:
        raise ValueError("Model routing requires explicit destination metadata")
    destination_prices = target_pricing if target_pricing is not None else pricing
    destination_caps = target_capabilities if target_capabilities is not None else capabilities
    same_route = (destination_prices.provider, destination_prices.model) == (features.provider, features.target_model)
    if not same_route and projection.strategy is not Strategy.MODEL_ROUTE:
        raise ValueError("Only MODEL_ROUTE can change destination")
    if projection.strategy is Strategy.NO_OP and (projection.input_tokens != features.original_input_tokens or projection.output_tokens != features.estimated_output_tokens or not same_route):
        raise ValueError("NO_OP must preserve original usage and route")
    baseline = original_cost(features, pricing, capabilities)
    target = quote_metadata(destination_prices, destination_caps, TokenUsage(input_tokens=projection.input_tokens,
        output_tokens=projection.output_tokens, cacheable_input_tokens=projection.cacheable_input_tokens,
        cache_hit_probability=projection.cache_hit_probability))
    with localcontext() as ctx:
        ctx.prec = 50
        latency_penalty = decimal_value(projection.added_latency_ms, "latency") * decimal_value(projection.latency_cost_per_ms_usd, "latency rate")
        loss = None if projection.quality_failure_probability is None else decimal_value(projection.quality_failure_probability, "failure probability") * decimal_value(policy.quality_failure_cost_usd, "customer failure cost")
        total = None if loss is None else target.total_cost + decimal_value(projection.compressor_cost_usd, "compressor cost") + decimal_value(projection.infrastructure_cost_usd, "infrastructure cost") + latency_penalty + loss
        net = None if total is None else baseline.total_cost - total
        destroyed = max(ZERO, max(ZERO, baseline.cache_discount_usd) - max(ZERO, target.cache_discount_usd))
        if baseline.cache_discount_usd == ZERO and target.cache_discount_usd == ZERO:
            impact = CacheImpact.NOT_APPLICABLE
        elif target.cache_discount_usd > baseline.cache_discount_usd:
            impact = CacheImpact.IMPROVED
        elif target.cache_discount_usd == baseline.cache_discount_usd:
            impact = CacheImpact.PRESERVED
        elif target.cache_discount_usd <= ZERO:
            impact = CacheImpact.DESTROYED
        else:
            impact = CacheImpact.REDUCED
        return StrategyEstimate(strategy=projection.strategy, estimated_target_cost=float(target.total_cost),
            estimated_compressor_cost=projection.compressor_cost_usd, estimated_added_latency_ms=projection.added_latency_ms,
            estimated_quality_failure_probability=projection.quality_failure_probability,
            expected_quality_loss_usd=None if loss is None else float(loss),
            cache_discount_destroyed_usd=float(destroyed), expected_net_value_usd=None if net is None else float(net),
            expected_token_reduction=max(0, features.original_input_tokens-projection.input_tokens), cache_impact=impact,
            confidence=projection.quality_confidence, estimated_infrastructure_cost_usd=projection.infrastructure_cost_usd,
            estimated_latency_penalty_usd=float(latency_penalty), estimated_total_cost_usd=None if total is None else float(total),
            target_provider=destination_prices.provider, target_model=destination_prices.model,
            destination_route_allowed=projection.destination_route_allowed,
            destination_context_window=destination_caps.context_window, estimated_input_tokens=projection.input_tokens,
            estimated_output_tokens=projection.output_tokens, native_compaction_lossless=projection.native_compaction_lossless,
            estimated_cacheable_input_tokens=projection.cacheable_input_tokens,
            estimated_cache_hit_probability=projection.cache_hit_probability,
            latency_cost_per_ms_usd=projection.latency_cost_per_ms_usd)


def invalid_strategy_estimate(strategy):
    return StrategyEstimate(strategy=strategy, estimated_target_cost=0, estimated_compressor_cost=0,
        estimated_added_latency_ms=0, estimated_quality_failure_probability=None, expected_quality_loss_usd=None,
        cache_discount_destroyed_usd=0, expected_net_value_usd=None, expected_token_reduction=0,
        cache_impact=CacheImpact.NOT_APPLICABLE, confidence=0, invalid_estimate=True)


def estimate_strategy(features, pricing, capabilities, policy, projection, *, target_pricing=None, target_capabilities=None):
    for value, kind in ((features, RequestFeatures), (pricing, ProviderPricing), (capabilities, ProviderCapabilities),
            (policy, PlannerPolicy), (projection, StrategyProjection)):
        if type(value) is not kind:
            raise TypeError("Typed metadata contracts required")
    try:
        for value in (features, pricing, capabilities, policy, projection, target_pricing, target_capabilities):
            if value is not None:
                value.__post_init__()
    except (TypeError, ValueError, ArithmeticError):
        return invalid_strategy_estimate(projection.strategy)
    try:
        return _estimate_strategy(features, pricing, capabilities, policy, projection,
            target_pricing=target_pricing, target_capabilities=target_capabilities)
    except (NumericBoundsError, ArithmeticError):
        return invalid_strategy_estimate(projection.strategy)
