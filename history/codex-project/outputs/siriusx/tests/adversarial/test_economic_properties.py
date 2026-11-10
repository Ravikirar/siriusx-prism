"""Seeded generative properties with an independent Decimal billing oracle."""
from dataclasses import replace
from decimal import Decimal
from random import Random
import pytest
from siriusx_optimizer import FallbackAction, PrivacyStatus, Strategy
from siriusx_optimizer.planner import plan_request, fallback_decision, FAILURES
from siriusx_optimizer.strategy_estimator import StrategyProjection, estimate_strategy


@pytest.mark.parametrize('seed', range(60))
def test_planner_selection_matches_independent_all_in_cost_oracle(economic_case, seed):
    rng = Random(seed)
    features, pricing, caps, policy = economic_case
    original = rng.randrange(1000, 150000)
    stable = rng.randrange(0, original + 1)
    probability = rng.choice([0, 0.1, 0.5, 0.9, 1])
    features = replace(features, original_input_tokens=original, stable_prefix_tokens=stable,
        dynamic_tokens=original - stable, cache_eligible=stable > 0, estimated_cache_hit_probability=probability if stable else 0)
    input_tokens = rng.randrange(0, original + 1)
    cacheable = rng.randrange(0, input_tokens + 1)
    target_hit = rng.choice([0, 0.1, 0.5, 1])
    compressor = rng.choice([0, 0.001, 0.1, 1])
    latency_ms = rng.choice([0, 10, 100, 10001])
    latency_rate = rng.choice([0, 0.00001, 0.001])
    failure = rng.choice([0, 0.0001, 0.1])
    confidence = rng.choice([0.1, 0.99, 1])
    candidate = estimate_strategy(features, pricing, caps, policy, StrategyProjection(strategy=Strategy.SEMANTIC_COMPRESSION,
        input_tokens=input_tokens, output_tokens=1000, cacheable_input_tokens=cacheable,
        cache_hit_probability=target_hit, compressor_cost_usd=compressor, added_latency_ms=latency_ms,
        latency_cost_per_ms_usd=latency_rate, quality_failure_probability=failure, quality_confidence=confidence))
    D = lambda value: Decimal(str(value))
    def bill(tokens, cache, hit):
        return (D(tokens) * D(2) - D(cache) * D(hit) * (D(2) - D('0.02')) + D(1000) * D(10)) / D(1000000)
    baseline = bill(original, stable, probability)
    total = bill(input_tokens, cacheable, target_hit) + D(compressor) + D(latency_ms) * D(latency_rate) + D(failure) * D(100)
    result = plan_request(features, pricing, caps, policy, (candidate,))
    eligible = baseline > total and confidence >= policy.minimum_quality_confidence and latency_ms <= policy.max_added_latency_ms
    assert (result.selected_strategy is Strategy.SEMANTIC_COMPRESSION) == eligible
    assert result.considered_strategies[0].expected_net_value_usd == pytest.approx(float(baseline - total), abs=1e-12)


@pytest.mark.parametrize('component', ['compressor', 'latency', 'quality', 'infrastructure', 'cache'])
def test_each_ignored_cost_component_would_create_false_token_savings(economic_case, component):
    features, prices, caps, policy = economic_case
    changes = dict(input_tokens=10000, output_tokens=1000, quality_failure_probability=0, quality_confidence=1)
    if component == 'compressor': changes['compressor_cost_usd'] = 0.5
    if component == 'infrastructure': changes['infrastructure_cost_usd'] = 0.5
    if component == 'latency': changes.update(added_latency_ms=100, latency_cost_per_ms_usd=0.01)
    if component == 'quality': changes['quality_failure_probability'] = 0.01
    if component == 'cache':
        features = replace(features, stable_prefix_tokens=49000, dynamic_tokens=1000, cache_eligible=True, estimated_cache_hit_probability=1)
    candidate = estimate_strategy(features, prices, caps, policy, StrategyProjection(strategy=Strategy.SEMANTIC_COMPRESSION, **changes))
    result = plan_request(features, prices, caps, policy, (candidate,))
    assert candidate.expected_token_reduction > 0
    assert result.selected_strategy is Strategy.NO_OP
    assert result.considered_strategies[0].expected_net_value_usd < 0


@pytest.mark.parametrize('strategy', [Strategy.PRUNE_CONTEXT, Strategy.NATIVE_COMPACTION, Strategy.SEMANTIC_COMPRESSION, Strategy.MODEL_ROUTE])
def test_unknown_risk_cannot_win_even_with_confidence_one(economic_case, strategy):
    f, p, c, policy = economic_case
    if strategy is Strategy.MODEL_ROUTE:
        target = dict(target_pricing=replace(p, model='CHEAPER', input_cost_per_million=0.001), target_capabilities=replace(c, model='CHEAPER'))
    else: target = {}
    estimate = estimate_strategy(f, p, c, policy, StrategyProjection(strategy=strategy,
        input_tokens=100, output_tokens=1000, quality_confidence=1, quality_failure_probability=None,
        destination_route_allowed=True), **target)
    result = plan_request(f, p, c, policy, (estimate,))
    assert result.selected_strategy is Strategy.NO_OP and estimate.expected_net_value_usd is None


@pytest.mark.parametrize('privacy', list(PrivacyStatus))
@pytest.mark.parametrize('original_allowed', [False, True])
@pytest.mark.parametrize('reason', sorted(FAILURES, key=lambda value: value.value))
def test_fallback_permission_cartesian_property(economic_case, privacy, original_allowed, reason):
    f, p, c, policy = economic_case
    f = replace(f, privacy_status=privacy, original_route_allowed=original_allowed)
    result = fallback_decision(f, p, c, policy, reason)
    expected_raw = privacy is PrivacyStatus.ALLOWED and original_allowed and reason.value not in {'PRIVACY_POLICY_BLOCKED', 'PROVIDER_ROUTE_FORBIDDEN'}
    assert (result.fallback_action is FallbackAction.RAW_FORWARD) == expected_raw
    if not expected_raw: assert result.selected_strategy is Strategy.STOP and not result.raw_forward_permitted


def test_forged_net_summary_is_recomputed_from_components(economic_case):
    f, p, c, policy = economic_case
    estimate = estimate_strategy(f, p, c, policy, StrategyProjection(strategy=Strategy.SEMANTIC_COMPRESSION,
        input_tokens=1, output_tokens=1000, compressor_cost_usd=100, quality_confidence=1, quality_failure_probability=0))
    estimate = replace(estimate, expected_net_value_usd=1000, estimated_total_cost_usd=0)
    result = plan_request(f, p, c, policy, (estimate,))
    assert result.selected_strategy is Strategy.NO_OP and result.considered_strategies[0].expected_net_value_usd < 0
