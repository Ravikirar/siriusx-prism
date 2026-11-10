from dataclasses import replace
from decimal import Decimal
import random
import pytest
from siriusx_optimizer import Strategy, ReasonCode, plan_request
from siriusx_optimizer.economics import StrategyCostInput, evaluate_economics
from siriusx_optimizer.pricing import PricingSchedule, TokenUsage
from siriusx_optimizer.provider_registry import ProviderRegistry
from siriusx_optimizer.strategy_estimator import StrategyProjection, estimate_strategy
from siriusx_optimizer.tokenization import TokenCount
from siriusx_optimizer.gateway.security import parse_payload, GatewayError


@pytest.mark.parametrize("number", ["NaN", "Infinity", "-Infinity", "1e9999", "-1e9999", "1e30", "-1e30"])
@pytest.mark.parametrize("nested", [False, True])
def test_numeric_overflow_in_all_compatible_fields(number, nested):
    extension = '"vendor":{"rate":' + number + '}' if nested else '"temperature":' + number
    with pytest.raises(GatewayError) as error:
        parse_payload(('{"model":"MODEL","messages":[],' + extension + '}').encode())
    assert str(error.value) == "INVALID_REQUEST" and error.value.__context__ is None


@pytest.mark.parametrize("bad", [-1, 10**10000, float("nan"), float("inf"), True], ids=["negative", "absurd", "nan", "infinity", "boolean"])
def test_absurd_token_counts(bad):
    with pytest.raises((ValueError, TypeError)):
        TokenCount(estimated_token_count=bad, tokenizer_confidence=1, exact=True)
    with pytest.raises((ValueError, TypeError)):
        TokenUsage(input_tokens=bad, output_tokens=0)


@pytest.mark.parametrize("bad", ["NaN", "Infinity", "-1", "1e999999", "1e-999999"])
def test_decimal_extremes(bad):
    with pytest.raises((ValueError, TypeError)):
        PricingSchedule(provider="TEST", model="MODEL", input_cost_per_million=Decimal(bad),
            cached_input_cost_per_million=None, output_cost_per_million=Decimal(1))


def test_invalid_estimate_result_is_never_planner_eligible(economic_case):
    f,p,c,policy = economic_case
    projection = StrategyProjection(strategy=Strategy.SEMANTIC_COMPRESSION, input_tokens=100, output_tokens=10,
        added_latency_ms=100, latency_cost_per_ms_usd=1e12, quality_failure_probability=0, quality_confidence=1)
    estimate = estimate_strategy(f,p,c,policy,projection)
    assert estimate.invalid_estimate and estimate.expected_net_value_usd is None
    decision = plan_request(f,p,c,policy,(estimate,))
    assert decision.selected_strategy is Strategy.NO_OP and ReasonCode.INVALID_ESTIMATE in decision.explanation


@pytest.mark.parametrize("bad", [Decimal("NaN"), Decimal("Infinity"), Decimal("1e999999"), Decimal("1e-999999"), Decimal(-1)])
def test_economics_invalid_rate_fails_closed(economic_case, bad):
    f,p,c,policy = economic_case; registry = ProviderRegistry(); registry.register(p,c)
    candidate = StrategyCostInput(candidate_id="TEST", strategy=Strategy.DEDUPLICATE, provider=p.provider, model=p.model,
        usage=TokenUsage(input_tokens=100, output_tokens=10), estimated_failure_probability=0)
    result = evaluate_economics(f,candidate,policy,registry,latency_cost_per_ms_usd=bad)
    assert not result.eligible and result.expected_net_value_usd is None
    assert result.rejection_reasons == (ReasonCode.INVALID_ESTIMATE,)


def test_deterministic_numeric_property_fuzz(economic_case):
    f,p,c,policy = economic_case; randomizer = random.Random(92371)
    for _ in range(200):
        value = randomizer.choice([float("nan"), float("inf"), -randomizer.random(), 10**randomizer.randint(13, 300)])
        with pytest.raises((ValueError, TypeError)):
            replace(p,input_cost_per_million=value)
    for _ in range(100):
        probability = randomizer.uniform(0,1)
        projection = StrategyProjection(strategy=Strategy.SEMANTIC_COMPRESSION, input_tokens=randomizer.randint(0,100000),
            output_tokens=100, quality_failure_probability=probability, quality_confidence=1)
        estimate = estimate_strategy(f,p,c,policy,projection)
        if not estimate.invalid_estimate and estimate.expected_net_value_usd is not None:
            assert abs(estimate.expected_net_value_usd) < 1e12
