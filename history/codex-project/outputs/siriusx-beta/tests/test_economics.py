"""Scenario fixtures use synthetic TEST DATA; none are current vendor rates."""
from dataclasses import replace
from decimal import Decimal, localcontext
from uuid import uuid4

import pytest

from siriusx_optimizer import ProviderCapabilities, RequestFeatures, Strategy, QualityStatus, PrivacyStatus, ReasonCode, default_policy
from siriusx_optimizer.economics import StrategyCostInput, baseline_cost, evaluate_economics, select_best_strategy
from siriusx_optimizer.pricing import PricingSchedule, TokenUsage
from siriusx_optimizer.provider_registry import ProviderRegistry

D = Decimal


def registry(input_rate="2", output_rate="10"):
    result = ProviderRegistry()
    result.register(PricingSchedule(provider="TEST", model="TEST-MODEL", input_cost_per_million=input_rate,
        cached_input_cost_per_million="0.2", output_cost_per_million=output_rate),
        ProviderCapabilities(provider="TEST", model="TEST-MODEL", supports_prompt_cache=True,
            supports_native_compaction=True, supports_streaming=True, supports_tools=True,
            supports_vision=True, context_window=200000, cache_minimum_tokens=1024, cache_requires_exact_prefix=True))
    return result


def features(cache_tokens=0, probability=0, **changes):
    values = dict(request_id=uuid4(), provider="TEST", target_model="TEST-MODEL", original_input_tokens=50000,
        estimated_output_tokens=1000, stable_prefix_tokens=cache_tokens, dynamic_tokens=50000-cache_tokens,
        retrieved_document_count=20, duplicate_token_estimate=30000, low_relevance_token_estimate=30000,
        tool_schema_tokens=0, image_count=0, cache_eligible=cache_tokens > 0,
        estimated_cache_hit_probability=probability, native_compaction_available=True, target_latency_ms=1000.0,
        semantic_compression_allowed=True, model_routing_allowed=True, privacy_status=PrivacyStatus.ALLOWED,
        original_route_allowed=True, high_stakes=False, user_bypass=False)
    values.update(changes)
    return RequestFeatures(**values)


def policy(**changes):
    return replace(default_policy(), **dict(allow_semantic_compression=True, allow_model_routing=True,
        allow_native_compaction=True, **changes))


def candidate(name="prune", strategy=Strategy.PRUNE_CONTEXT, tokens=20000, **changes):
    values = dict(candidate_id=name, strategy=strategy, provider="TEST", model="TEST-MODEL",
        usage=TokenUsage(input_tokens=tokens, output_tokens=1000), compressor_model_cost_usd=D(0),
        infrastructure_cost_estimate_usd=D("0.001"), estimated_failure_probability=D(0),
        quality_confidence=D(1), quality_status=QualityStatus.PASS, privacy_status=PrivacyStatus.ALLOWED,
        destination_route_allowed=True)
    values.update(changes)
    return StrategyCostInput(**values)


def test_scenario_a_cache_preserving_wins_and_cache_loss_not_double_counted():
    f, r, p = features(40000, 0.9), registry(), policy()
    preserved = candidate("cache", Strategy.CACHE_ALIGN, 50000,
        usage=TokenUsage(input_tokens=50000, output_tokens=1000, cacheable_input_tokens=40000, cache_hit_probability=D(1)),
        infrastructure_cost_estimate_usd=D(0))
    compressed = candidate("compress", Strategy.SEMANTIC_COMPRESSION, compressor_model_cost_usd=D("0.005"), infrastructure_cost_estimate_usd=D(0))
    assert baseline_cost(f, r).total_cost == D("0.0452")
    result = evaluate_economics(f, compressed, p, r)
    assert result.optimized_expected_total_cost == D("0.055")
    assert result.cache_discount_destroyed_usd == D("0.0648")
    assert result.expected_net_value_usd == D("-0.0098")
    assert not result.eligible
    assert select_best_strategy(f, [compressed, preserved], p, r).candidate_id == "cache"


def test_scenario_b_pruning_beats_raw_with_no_cache():
    result = evaluate_economics(features(), candidate(), policy(), registry())
    assert result.baseline_expected_total_cost == D("0.11")
    assert result.optimized_expected_total_cost == D("0.051")
    assert result.expected_net_value_usd == D("0.059")
    assert result.cache_discount_destroyed_usd == 0
    assert result.eligible


def test_scenario_c_compressor_cost_exceeds_avoided_input_cost():
    c = candidate(strategy=Strategy.SEMANTIC_COMPRESSION, compressor_model_cost_usd=D("0.006"), infrastructure_cost_estimate_usd=D(0))
    result = evaluate_economics(features(), c, policy(), registry(input_rate="0.1"))
    assert result.expected_net_value_usd == D("-0.003")
    assert not result.eligible
    assert ReasonCode.NET_VALUE_NEGATIVE in result.rejection_reasons


def test_scenario_d_latency_penalty_makes_compression_negative():
    c = candidate(strategy=Strategy.SEMANTIC_COMPRESSION, estimated_added_latency_ms=D(300))
    result = evaluate_economics(features(), c, policy(max_added_latency_ms=1000), registry(), latency_cost_per_ms_usd=D("0.001"))
    assert result.latency_penalty_usd == D("0.3")
    assert result.expected_net_value_usd == D("-0.241")
    assert not result.eligible


def test_scenario_e_customer_failure_cost_overrides_nominal_token_savings():
    c = candidate(strategy=Strategy.SEMANTIC_COMPRESSION, tokens=1000, estimated_failure_probability=D("0.2"))
    result = evaluate_economics(features(), c, policy(quality_failure_cost_usd=10), registry())
    assert result.expected_quality_loss_usd == D(2)
    assert result.expected_net_value_usd < 0
    assert not result.eligible


def test_scenario_f_rank_positive_strategies_subject_to_latency_limit():
    cheap = candidate("better", tokens=20000, estimated_added_latency_ms=D(100))
    less_cheap = candidate("other", tokens=30000)
    r, p, f = registry(), policy(), features()
    assert evaluate_economics(f, less_cheap, p, r).eligible
    assert select_best_strategy(f, [less_cheap, cheap], p, r).candidate_id == "better"
    assert select_best_strategy(f, [less_cheap, replace(cheap, estimated_added_latency_ms=D(101))], p, r).candidate_id == "other"


def test_absolute_and_percent_margins_are_both_required_and_inclusive():
    c = candidate(infrastructure_cost_estimate_usd=D(0))
    r, f = registry(output_rate="0"), features(estimated_output_tokens=0)
    c = replace(c, usage=TokenUsage(input_tokens=20000, output_tokens=0))
    result = evaluate_economics(f, c, policy(minimum_net_saving_usd=0.06, minimum_net_saving_percent=60), r)
    assert result.expected_net_value_usd == D("0.06") and result.expected_net_value_percent == D(60)
    assert result.economically_eligible
    for p in (policy(minimum_net_saving_usd=0.060001), policy(minimum_net_saving_percent=60.0001)):
        assert not evaluate_economics(f, c, p, r).eligible


def test_all_overheads_are_included_once():
    c = candidate(compressor_model_cost_usd=D("0.002"), infrastructure_cost_estimate_usd=D("0.003"),
        estimated_added_latency_ms=D(10), estimated_failure_probability=D("0.001"))
    result = evaluate_economics(features(), c, policy(quality_failure_cost_usd=2), registry(),
        latency_cost_per_ms_usd=D("0.0001"), baseline_infrastructure_cost_usd=D("0.004"))
    assert result.baseline_expected_total_cost == D("0.114")
    assert result.optimized_expected_total_cost == D("0.058")
    assert result.expected_net_value_usd == D("0.056")


def test_changed_output_cost_can_outweigh_input_savings():
    c = candidate(usage=TokenUsage(input_tokens=1000, output_tokens=20000))
    assert evaluate_economics(features(), c, policy(), registry()).expected_net_value_usd < 0


@pytest.mark.parametrize("status", [PrivacyStatus.BLOCKED, PrivacyStatus.UNKNOWN])
def test_privacy_failure_cannot_win_even_if_economics_positive(status):
    f, c, p, r = features(privacy_status=status), candidate(), policy(), registry()
    result = evaluate_economics(f, c, p, r)
    assert result.economically_eligible and not result.hard_gates_passed
    assert ReasonCode.PRIVACY_POLICY_BLOCKED in result.rejection_reasons
    assert select_best_strategy(f, [c], p, r) is None


def test_destination_privacy_and_route_are_separate_gates():
    for c in (candidate(privacy_status=PrivacyStatus.BLOCKED), candidate(destination_route_allowed=False)):
        assert not evaluate_economics(features(), c, policy(), registry()).eligible


@pytest.mark.parametrize("changes", [{"quality_status": QualityStatus.FAIL}, {"quality_status": QualityStatus.WARN},
    {"quality_status": QualityStatus.UNKNOWN}, {"quality_confidence": None}, {"quality_confidence": D("0.98")}])
def test_quality_gate_cannot_be_rescued_by_low_failure_cost(changes):
    result = evaluate_economics(features(), candidate(**changes), policy(quality_failure_cost_usd=0), registry())
    assert result.expected_net_value_usd > 0 and not result.eligible


def test_unknown_failure_probability_is_not_silently_zero():
    result = evaluate_economics(features(), candidate(estimated_failure_probability=None), policy(), registry())
    assert result.expected_quality_loss_usd is None
    assert result.optimized_expected_total_cost is None and result.expected_net_value_usd is None
    assert not result.eligible


def test_permissions_bypass_and_capability_restrict_ranking():
    r, f, c = registry(), features(), candidate(strategy=Strategy.SEMANTIC_COMPRESSION)
    assert not evaluate_economics(f, c, replace(policy(), allow_semantic_compression=False), r).eligible
    assert not evaluate_economics(replace(f, semantic_compression_allowed=False), c, policy(), r).eligible
    assert not evaluate_economics(replace(f, user_bypass=True), c, policy(), r).eligible
    compact = candidate(strategy=Strategy.NATIVE_COMPACTION)
    record = r.get("TEST", "TEST-MODEL")
    r.register(record.pricing, replace(record.capabilities, supports_native_compaction=False), replace=True)
    assert not evaluate_economics(f, compact, policy(), r).eligible


def test_ties_are_deterministic_and_duplicate_ids_rejected():
    a, b = candidate("a"), candidate("b")
    assert select_best_strategy(features(), [b, a], policy(), registry()).candidate_id == "a"
    assert select_best_strategy(features(), [a, b], policy(), registry()).candidate_id == "a"
    with pytest.raises(ValueError, match="Duplicate"):
        select_best_strategy(features(), [a, a], policy(), registry())


def test_zero_baseline_percentage_and_no_positive_selection():
    r = registry(input_rate="0", output_rate="0")
    c = candidate(infrastructure_cost_estimate_usd=D(0))
    p = policy(minimum_net_saving_usd=0, minimum_net_saving_percent=0)
    result = evaluate_economics(features(), c, p, r)
    assert result.expected_net_value_percent == 0 and result.economically_eligible
    assert select_best_strategy(features(), [c], p, r) is None
    result = evaluate_economics(features(), candidate(), p, r)
    assert result.expected_net_value_percent is None and not result.economically_eligible


@pytest.mark.parametrize("field", ["compressor_model_cost_usd", "infrastructure_cost_estimate_usd",
    "estimated_added_latency_ms", "estimated_failure_probability", "quality_confidence"])
@pytest.mark.parametrize("bad", [True, D("-1"), D("NaN"), D("Infinity")])
def test_invalid_candidate_numeric_values(field, bad):
    with pytest.raises((TypeError, ValueError)):
        candidate(**{field: bad})


def test_control_strategies_and_empty_ranking():
    with pytest.raises(ValueError):
        candidate(strategy=Strategy.STOP)
    assert select_best_strategy(features(), [], policy(), registry()) is None


def test_price_tier_crossing_can_create_positive_value():
    r = registry()
    record = r.get("TEST", "TEST-MODEL")
    r.register(replace(record.pricing, long_context_threshold_tokens=40000,
        long_context_input_cost_per_million=D(4), long_context_output_cost_per_million=D(20)), record.capabilities, replace=True)
    result = evaluate_economics(features(), candidate(), policy(), r)
    assert result.baseline_expected_total_cost == D("0.22")
    assert result.expected_net_value_usd == D("0.169")


def test_forbidden_original_destination_cannot_be_reauthorized_by_candidate():
    result = evaluate_economics(features(original_route_allowed=False), candidate(), policy(), registry())
    assert not result.eligible
    assert ReasonCode.PROVIDER_ROUTE_FORBIDDEN in result.rejection_reasons


def test_no_op_and_raw_forward_must_preserve_original_usage():
    for strategy in (Strategy.NO_OP, Strategy.RAW_FORWARD):
        with pytest.raises(ValueError, match="preserve"):
            evaluate_economics(features(), candidate(strategy=strategy), policy(), registry())
        c = candidate(strategy=strategy, tokens=50000, infrastructure_cost_estimate_usd=D(0))
        result = evaluate_economics(features(), c, policy(), registry())
        assert result.expected_net_value_usd == 0


def test_model_routing_uses_destination_prices_and_can_preserve_forbidden_raw_route():
    r = registry()
    record = r.get("TEST", "TEST-MODEL")
    r.register(replace(record.pricing, provider="OTHER", model="CHEAPER", input_cost_per_million=D(1)),
        replace(record.capabilities, provider="OTHER", model="CHEAPER"))
    c = candidate(strategy=Strategy.MODEL_ROUTE, provider="OTHER", model="CHEAPER", tokens=50000)
    result = evaluate_economics(features(original_route_allowed=False), c, policy(), r)
    assert result.expected_net_value_usd == D("0.049") and result.eligible
    assert select_best_strategy(features(), [c], replace(policy(), allow_model_routing=False), r) is None


def test_ranking_keeps_exact_decimal_value_with_low_ambient_precision():
    a = candidate("a", infrastructure_cost_estimate_usd=D("0.001000000000000000000000000001"))
    b = candidate("b", infrastructure_cost_estimate_usd=D("0.001"))
    with localcontext() as context:
        context.prec = 3
        assert select_best_strategy(features(), [a, b], policy(), registry()).candidate_id == "b"
