"""Mandatory revised economics. Receives ephemeral structure, exports metadata only."""
from dataclasses import dataclass
from decimal import Decimal, localcontext
from .contracts import Contract
from .enums import CacheImpact, ReasonCode, Strategy
from .pricing import TokenUsage, decimal_value
from .strategy_estimator import original_cost, quote_metadata


@dataclass(frozen=True, slots=True, kw_only=True)
class ExecutionObservation(Contract):
    """Trusted measured costs when known; None preserves the configured estimate."""
    compressor_cost_usd: float | None = None
    infrastructure_cost_usd: float | None = None
    added_latency_ms: float | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class RevisedEconomics(Contract):
    eligible: bool
    reason_code: ReasonCode | None
    baseline_cost_usd: float
    target_cost_usd: float
    compressor_cost_usd: float
    infrastructure_cost_usd: float
    latency_penalty_usd: float
    quality_loss_usd: float
    total_cost_usd: float
    expected_net_value_usd: float
    cache_discount_destroyed_usd: float
    cache_impact: CacheImpact
    added_latency_ms: float
    input_tokens: int
    tokenizer_exact: bool


def _prefix(request):
    messages = []
    for message in request["messages"]:
        if not message.get("static", message["role"] in {"system", "developer"}) or message["role"] == "tool" or "tool_calls" in message or type(message["content"]) is list:
            break
        messages.append(message)
    return (request.get("system"), request.get("few_shot_examples", []), request.get("tools", []), messages)


def revalidate_economics(original, transformed, context, metadata, count, elapsed_ms,
        observation: ExecutionObservation = ExecutionObservation()) -> RevisedEconomics:
    """Actual whole-request counts override heuristic totals. Exact cache counts
    are unavailable from a whole-request counter alone: conservatively credit no
    cached pool in that case. Never invent measured compressor billing.
    """
    observation.__post_init__()
    d, f, policy = context.decision, context.features, context.policy
    selected = [e for e in d.considered_strategies if e.strategy is d.selected_strategy and
        (e.target_provider or f.provider, e.target_model or f.target_model) == (d.target_provider, d.target_model) and
        e.expected_net_value_usd == d.expected_net_value_usd and e.estimated_total_cost_usd == d.expected_cost_after_usd and
        e.confidence == d.quality_confidence and e.estimated_quality_failure_probability == d.quality_risk]
    if not selected or d.quality_risk is None:
        raise ValueError("Revised economic metadata unavailable")
    baseline = original_cost(f, context.pricing, context.capabilities)
    same_route = (d.target_provider, d.target_model) == (f.provider, f.target_model)
    caps = context.capabilities if same_route else context.destination_capabilities
    prices = context.pricing if same_route else context.destination_pricing
    stable = 0
    hit = 0
    if same_route and _prefix(original) == _prefix(transformed) and f.cache_eligible and not count.exact:
        stable = min(f.stable_prefix_tokens, metadata.stable_tokens, count.estimated_token_count)
        hit = f.estimated_cache_hit_probability
        if d.selected_strategy is Strategy.CACHE_ALIGN:
            # This strategy alone is authorized to improve reuse probability.
            hit = min(e.estimated_cache_hit_probability if e.estimated_cache_hit_probability is not None else hit for e in selected)
            stable = min(stable, min(e.estimated_cacheable_input_tokens if e.estimated_cacheable_input_tokens is not None else stable for e in selected))
    output = max([f.estimated_output_tokens] + [original[key] for key in
        ("max_tokens", "max_output_tokens", "max_completion_tokens") if key in original])
    target = quote_metadata(prices, caps, TokenUsage(input_tokens=count.estimated_token_count,
        output_tokens=output, cacheable_input_tokens=stable, cache_hit_probability=hit))
    with localcontext() as arithmetic:
        arithmetic.prec = 50
        compressor = decimal_value(observation.compressor_cost_usd if observation.compressor_cost_usd is not None else max(e.estimated_compressor_cost for e in selected), "compressor cost")
        infrastructure = decimal_value(observation.infrastructure_cost_usd if observation.infrastructure_cost_usd is not None else max(e.estimated_infrastructure_cost_usd for e in selected), "infrastructure cost")
        elapsed = decimal_value(elapsed_ms, "execution latency")
        latency = max(elapsed, decimal_value(observation.added_latency_ms, "observed latency")) if observation.added_latency_ms is not None else elapsed
        # A missing measurement does not erase a previously estimated penalty.
        penalties = []
        for estimate in selected:
            rate = estimate.latency_cost_per_ms_usd
            if rate is None and estimate.estimated_added_latency_ms:
                rate = decimal_value(estimate.estimated_latency_penalty_usd, "latency penalty") / decimal_value(estimate.estimated_added_latency_ms, "estimated latency")
            penalty = decimal_value(estimate.estimated_latency_penalty_usd, "latency penalty") if rate is None else latency * decimal_value(rate, "latency rate")
            penalties.append(penalty)
        latency_penalty = max(penalties)
        loss = decimal_value(d.quality_risk, "risk") * decimal_value(policy.quality_failure_cost_usd, "failure cost")
        total = target.total_cost + compressor + infrastructure + latency_penalty + loss
        net = baseline.total_cost - total
        percent = Decimal(0) if baseline.total_cost == 0 else net / baseline.total_cost * 100
        reason = (ReasonCode.LATENCY_BUDGET_EXCEEDED if latency > decimal_value(policy.max_added_latency_ms, "latency budget") else
            ReasonCode.POST_EXEC_NET_VALUE_NEGATIVE if net <= 0 else
            ReasonCode.POST_EXEC_SAVING_BELOW_THRESHOLD if net < decimal_value(policy.minimum_net_saving_usd, "saving threshold") or percent < decimal_value(policy.minimum_net_saving_percent, "percentage threshold") else None)
        destroyed = max(Decimal(0), max(Decimal(0), baseline.cache_discount_usd) - max(Decimal(0), target.cache_discount_usd))
        impact = (CacheImpact.NOT_APPLICABLE if baseline.cache_discount_usd == target.cache_discount_usd == 0 else
            CacheImpact.IMPROVED if target.cache_discount_usd > baseline.cache_discount_usd else
            CacheImpact.PRESERVED if target.cache_discount_usd == baseline.cache_discount_usd else
            CacheImpact.DESTROYED if target.cache_discount_usd <= 0 else CacheImpact.REDUCED)
        return RevisedEconomics(eligible=reason is None, reason_code=reason, baseline_cost_usd=float(baseline.total_cost),
            target_cost_usd=float(target.total_cost), compressor_cost_usd=float(compressor), infrastructure_cost_usd=float(infrastructure),
            latency_penalty_usd=float(latency_penalty), quality_loss_usd=float(loss), total_cost_usd=float(total),
            expected_net_value_usd=float(net), cache_discount_destroyed_usd=float(destroyed), cache_impact=impact,
            added_latency_ms=float(latency), input_tokens=count.estimated_token_count, tokenizer_exact=count.exact)
