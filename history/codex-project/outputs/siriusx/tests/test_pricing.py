"""All prices in this module are synthetic TEST DATA, not vendor prices."""
from dataclasses import FrozenInstanceError, replace
from decimal import Decimal, localcontext

import pytest

from siriusx_optimizer.contracts import ProviderCapabilities, ProviderPricing
from siriusx_optimizer.pricing import PricingSchedule, TokenUsage, expected_token_cost
from siriusx_optimizer.provider_registry import ProviderRegistry

D = Decimal


def test_prices(**changes):
    values = dict(provider="test-provider", model="test-model", input_cost_per_million=D("2"),
        cached_input_cost_per_million=D("0.2"), output_cost_per_million=D("10"))
    values.update(changes)
    return PricingSchedule(**values)


# Factory only, not a test function.
test_prices.__test__ = False


def capabilities(**changes):
    values = dict(provider="test-provider", model="test-model", supports_prompt_cache=True,
        supports_native_compaction=True, supports_streaming=True, supports_tools=True,
        supports_vision=True, context_window=128000, cache_minimum_tokens=1024,
        cache_requires_exact_prefix=True)
    values.update(changes)
    return ProviderCapabilities(**values)


@pytest.mark.parametrize("probability,expected", [("0", "0.11"), ("0.5", "0.074"), ("1", "0.038")])
def test_expected_cache_probability_bill(probability, expected):
    cost = expected_token_cost(test_prices(), TokenUsage(input_tokens=50000, output_tokens=1000,
        cacheable_input_tokens=40000, cache_hit_probability=D(probability)))
    assert cost.total_cost == D(expected)
    assert cost.expected_cached_tokens + cost.expected_uncached_tokens == 50000
    assert cost.total_cost == cost.cached_input_cost + cost.uncached_input_cost + cost.output_cost
    assert cost.total_cost + cost.cache_discount_usd == D("0.11")


def test_output_cost_is_never_dropped():
    cost = expected_token_cost(test_prices(), TokenUsage(input_tokens=0, output_tokens=20000))
    assert cost.total_cost == D("0.2")


def test_decimal_configuration_is_exact():
    p = test_prices(input_cost_per_million="0.123456789012345678901234567890123456")
    result = expected_token_cost(p, TokenUsage(input_tokens=1000000, output_tokens=0))
    assert result.total_cost == D("0.123456789012345678901234567890123456")
    with localcontext() as context:
        context.prec = 3
        assert expected_token_cost(p, TokenUsage(input_tokens=1000000, output_tokens=0)).total_cost == result.total_cost


def test_frozen_pricing_contract_adapter():
    p = ProviderPricing(provider="test-provider", model="test-model", input_cost_per_million=2.0,
        cached_input_cost_per_million=0.2, output_cost_per_million=10.0)
    assert PricingSchedule.from_contract(p) == test_prices()
    assert expected_token_cost(p, TokenUsage(input_tokens=1000, output_tokens=0)).total_cost == D("0.002")


@pytest.mark.parametrize("bad", [True, None, "bad", "NaN", "Infinity", D("-1"), -0.1])
def test_invalid_prices_rejected(bad):
    with pytest.raises((TypeError, ValueError)):
        test_prices(input_cost_per_million=bad)


@pytest.mark.parametrize("bad", [True, 1.5, -1, "100"])
def test_token_counts_require_nonnegative_integer(bad):
    with pytest.raises(ValueError):
        TokenUsage(input_tokens=bad, output_tokens=0)


@pytest.mark.parametrize("bad", [True, "NaN", "Infinity", D("1.001"), D("-0.1")])
def test_invalid_cache_probability_rejected(bad):
    with pytest.raises((TypeError, ValueError)):
        TokenUsage(input_tokens=1000, output_tokens=0, cache_hit_probability=bad)


def test_cached_tokens_must_be_subset():
    with pytest.raises(ValueError):
        TokenUsage(input_tokens=10, output_tokens=0, cacheable_input_tokens=11)


def test_unknown_cached_rate_requires_no_expected_hits():
    p = test_prices(cached_input_cost_per_million=None)
    assert expected_token_cost(p, TokenUsage(input_tokens=1000, output_tokens=0)).total_cost == D("0.002")
    with pytest.raises(ValueError, match="configured cached"):
        expected_token_cost(p, TokenUsage(input_tokens=1000, output_tokens=0,
            cacheable_input_tokens=1000, cache_hit_probability=D("0.5")))


@pytest.mark.parametrize("count,rate", [(50000, "2"), (50001, "4")])
def test_long_context_boundary_is_strictly_above_threshold(count, rate):
    p = test_prices(long_context_threshold_tokens=50000, long_context_input_cost_per_million=D("4"),
        long_context_cached_input_cost_per_million=D("0.4"), long_context_output_cost_per_million=D("20"))
    cost = expected_token_cost(p, TokenUsage(input_tokens=count, output_tokens=1000))
    assert cost.uncached_input_cost == D(count) * D(rate) / D(1000000)
    assert cost.output_cost == (D("0.02") if count > 50000 else D("0.01"))
    assert cost.long_context_applied is (count > 50000)


def test_long_context_output_rate_inherits_base_but_cache_rate_must_be_known():
    p = test_prices(long_context_threshold_tokens=1000, long_context_input_cost_per_million=D("4"))
    assert expected_token_cost(p, TokenUsage(input_tokens=2000, output_tokens=1000)).output_cost == D("0.01")
    with pytest.raises(ValueError):
        expected_token_cost(p, TokenUsage(input_tokens=2000, output_tokens=0,
            cacheable_input_tokens=2000, cache_hit_probability=D(1)))


@pytest.mark.parametrize("changes", [{"long_context_input_cost_per_million": D(4)},
    {"long_context_threshold_tokens": 0, "long_context_input_cost_per_million": D(4)},
    {"long_context_threshold_tokens": 1000}, {"currency": "usd"}])
def test_invalid_pricing_configuration(changes):
    with pytest.raises(ValueError):
        test_prices(**changes)


def test_non_usd_rates_must_be_converted_before_comparing():
    with pytest.raises(ValueError, match="USD"):
        expected_token_cost(test_prices(currency="EUR"), TokenUsage(input_tokens=100, output_tokens=0))


def test_arbitrary_provider_registry_is_empty_and_explicit():
    registry = ProviderRegistry()
    assert registry.keys() == ()
    with pytest.raises(KeyError):
        registry.get("unknown", "unknown")
    for provider in ("local:custom", "arbitrary-provider"):
        registry.register(test_prices(provider=provider), capabilities(provider=provider))
    assert len(registry.keys()) == 2
    assert registry.get("local:custom", "test-model").pricing.input_cost_per_million == D(2)
    with pytest.raises(FrozenInstanceError):
        registry.get("local:custom", "test-model").pricing.currency = "EUR"


def test_registry_identity_duplicates_and_explicit_replace():
    registry = ProviderRegistry()
    with pytest.raises(ValueError):
        registry.register(test_prices(), capabilities(model="different"))
    registry.register(test_prices(), capabilities())
    with pytest.raises(ValueError):
        registry.register(test_prices(), capabilities())
    registry.register(test_prices(input_cost_per_million="3"), capabilities(), replace=True)
    assert registry.get("test-provider", "test-model").pricing.input_cost_per_million == D(3)


@pytest.mark.parametrize("caps", [capabilities(supports_prompt_cache=False, cache_minimum_tokens=0,
    cache_requires_exact_prefix=False), capabilities(cache_minimum_tokens=5000)])
def test_capability_ineligible_cache_billed_uncached(caps):
    registry = ProviderRegistry()
    registry.register(test_prices(), caps)
    usage = TokenUsage(input_tokens=4000, output_tokens=0, cacheable_input_tokens=4000, cache_hit_probability=D(1))
    assert registry.quote("test-provider", "test-model", usage).total_cost == D("0.008")


def test_registry_context_window_includes_reserved_output():
    registry = ProviderRegistry()
    registry.register(test_prices(), capabilities())
    registry.quote("test-provider", "test-model", TokenUsage(input_tokens=127000, output_tokens=1000))
    with pytest.raises(ValueError, match="context window"):
        registry.quote("test-provider", "test-model", TokenUsage(input_tokens=127000, output_tokens=1001))
