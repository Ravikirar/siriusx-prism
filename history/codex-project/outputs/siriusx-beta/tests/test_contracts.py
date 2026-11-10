"""Contract boundaries, not a mock implementation of the future planner."""
from dataclasses import FrozenInstanceError, fields, replace
from itertools import product
from uuid import uuid4, uuid5, NAMESPACE_DNS

import pytest

from siriusx_optimizer import (
    CacheImpact, FallbackAction, PlannerDecision, PlannerPolicy, PrivacyStatus,
    ProviderCapabilities, ProviderPricing, QualityStatus, ReasonCode,
    RequestFeatures, Strategy, StrategyEstimate, default_policy,
)


def pricing(**changes):
    return ProviderPricing(**dict(provider="example", model="model-v1", input_cost_per_million=2.0,
        cached_input_cost_per_million=0.2, output_cost_per_million=10.0, **changes))


def features(**changes):
    values = dict(request_id=uuid4(), provider="example", target_model="model-v1",
        original_input_tokens=50000, estimated_output_tokens=1000, stable_prefix_tokens=40000,
        dynamic_tokens=10000, retrieved_document_count=10, duplicate_token_estimate=2000,
        low_relevance_token_estimate=3000, tool_schema_tokens=100, image_count=0,
        cache_eligible=True, estimated_cache_hit_probability=0.9, native_compaction_available=True,
        target_latency_ms=1000.0, semantic_compression_allowed=False, model_routing_allowed=False,
        privacy_status=PrivacyStatus.ALLOWED, original_route_allowed=True, high_stakes=False,
        user_bypass=False)
    values.update(changes)
    return RequestFeatures(**values)


def estimate(**changes):
    values = dict(strategy=Strategy.CACHE_ALIGN, estimated_target_cost=0.028,
        estimated_compressor_cost=0.0, estimated_added_latency_ms=0.0,
        estimated_quality_failure_probability=0.0, expected_quality_loss_usd=0.0,
        cache_discount_destroyed_usd=0.0, expected_net_value_usd=0.072,
        expected_token_reduction=0, cache_impact=CacheImpact.IMPROVED, confidence=1.0)
    values.update(changes)
    return StrategyEstimate(**values)


def decision(**changes):
    values = dict(selected_strategy=Strategy.CACHE_ALIGN, reason_code=ReasonCode.CACHE_MORE_ECONOMICAL,
        target_model="model-v1", expected_net_value_usd=0.072, expected_cost_before_usd=0.1,
        expected_cost_after_usd=0.028, expected_added_latency_ms=0.0, quality_risk=0.0,
        cache_impact=CacheImpact.IMPROVED, fallback_action=FallbackAction.RAW_FORWARD,
        raw_forward_permitted=True, considered_strategies=(estimate(),),
        explanation=(ReasonCode.CACHE_PREFIX_PRESERVED,), privacy_status=PrivacyStatus.ALLOWED,
        original_route_allowed=True, destination_route_allowed=True, quality_status=QualityStatus.PASS,
        quality_confidence=1.0, minimum_quality_confidence=0.99)
    values.update(changes)
    return PlannerDecision(**values)


def stopped(**changes):
    values = dict(selected_strategy=Strategy.STOP, reason_code=ReasonCode.PRIVACY_POLICY_BLOCKED,
        fallback_action=FallbackAction.STOP, raw_forward_permitted=False, privacy_status=PrivacyStatus.BLOCKED,
        expected_net_value_usd=0.0, expected_cost_after_usd=0.0)
    values.update(changes)
    return decision(**values)


ENUMS = [Strategy, QualityStatus, PrivacyStatus, CacheImpact, FallbackAction, ReasonCode]


@pytest.mark.parametrize("enum", ENUMS)
def test_enum_values_are_unique_and_round_trip(enum):
    assert len(enum) == len(enum.__members__)
    for member in enum:
        assert enum(member.value) is member
        assert str(member) == member.value
    with pytest.raises(ValueError):
        enum("not-a-member")


@pytest.mark.parametrize("obj", [pricing(), features(), default_policy(), estimate(), decision(), stopped(),
    ProviderCapabilities(provider="example", model="model-v1", supports_prompt_cache=True,
        supports_native_compaction=True, supports_streaming=True, supports_tools=True,
        supports_vision=False, context_window=128000, cache_minimum_tokens=1024,
        cache_requires_exact_prefix=True)])
def test_all_contracts_round_trip_and_are_frozen(obj):
    assert type(obj).from_json(obj.to_json()) == obj
    assert type(obj).from_dict(obj.to_dict()) == obj
    with pytest.raises(FrozenInstanceError):
        setattr(obj, fields(obj)[0].name, None)
    with pytest.raises((TypeError, AttributeError)):
        obj.raw_prompt = "forbidden"


@pytest.mark.parametrize("bad", [-1, float("nan"), float("inf"), float("-inf"), True, "2"])
def test_costs_reject_invalid_numbers(bad):
    with pytest.raises((TypeError, ValueError)):
        replace(pricing(), input_cost_per_million=bad)


@pytest.mark.parametrize("bad", [-1, 1.2, True, "100"])
def test_counts_require_nonnegative_integers(bad):
    with pytest.raises((TypeError, ValueError)):
        features(image_count=bad)


@pytest.mark.parametrize("field", ["minimum_quality_confidence", "minimum_net_saving_usd",
    "minimum_net_saving_percent", "max_added_latency_ms", "quality_failure_cost_usd"])
def test_policy_negative_values_rejected(field):
    with pytest.raises(ValueError):
        replace(default_policy(), **{field: -0.01})


def test_policy_probability_and_percentage_bounds():
    with pytest.raises(ValueError):
        replace(default_policy(), minimum_quality_confidence=1.01)
    with pytest.raises(ValueError):
        replace(default_policy(), minimum_net_saving_percent=100.01)
    assert replace(default_policy(), minimum_net_saving_percent=100).minimum_net_saving_percent == 100


@pytest.mark.parametrize("status,route,flag", list(product(PrivacyStatus, [False, True], [False, True])))
def test_raw_fallback_policy_is_conditional(status, route, flag):
    p = replace(default_policy(), raw_fallback_allowed=flag)
    assert p.permits_raw_fallback(features(privacy_status=status, original_route_allowed=route)) is (
        flag and status is PrivacyStatus.ALLOWED and route)


@pytest.mark.parametrize("strategy,action,permission", list(product(Strategy, FallbackAction, [False, True])))
def test_privacy_blocked_never_authorizes_raw_forward(strategy, action, permission):
    if strategy is Strategy.STOP and action is FallbackAction.STOP and not permission:
        assert stopped().selected_strategy is Strategy.STOP
    else:
        with pytest.raises(ValueError):
            stopped(selected_strategy=strategy, fallback_action=action, raw_forward_permitted=permission)


@pytest.mark.parametrize("reason", [ReasonCode.PRIVACY_POLICY_BLOCKED, ReasonCode.PROVIDER_ROUTE_FORBIDDEN,
    ReasonCode.RAW_ROUTE_FORBIDDEN])
def test_privacy_reason_alone_cannot_enable_forwarding(reason):
    with pytest.raises(ValueError):
        decision(reason_code=reason, privacy_status=PrivacyStatus.ALLOWED)


@pytest.mark.parametrize("status", [PrivacyStatus.BLOCKED, PrivacyStatus.UNKNOWN])
def test_non_allowed_privacy_requires_stop_even_with_unrelated_reason(status):
    with pytest.raises(ValueError):
        decision(privacy_status=status, reason_code=ReasonCode.CACHE_MORE_ECONOMICAL)


def test_forbidden_destination_requires_stop():
    with pytest.raises(ValueError):
        decision(destination_route_allowed=False)
    assert stopped(destination_route_allowed=False).fallback_action is FallbackAction.STOP


def test_forbidden_original_route_cannot_be_raw_fallback():
    with pytest.raises(ValueError):
        decision(original_route_allowed=False)
    # A separately permitted destination may be modeled, with no raw fallback.
    assert decision(original_route_allowed=False, raw_forward_permitted=False,
        fallback_action=FallbackAction.NONE).raw_forward_permitted is False


@pytest.mark.parametrize("strategy", [Strategy.PRUNE_CONTEXT, Strategy.NATIVE_COMPACTION,
    Strategy.SEMANTIC_COMPRESSION, Strategy.MODEL_ROUTE])
@pytest.mark.parametrize("status,confidence,risk", [(QualityStatus.UNKNOWN, None, None),
    (QualityStatus.WARN, 1.0, 0.0), (QualityStatus.FAIL, 1.0, 0.0),
    (QualityStatus.PASS, 0.98, 0.0), (QualityStatus.PASS, 1.0, None)])
def test_lossy_quality_gate_cannot_be_rescued_by_large_savings(strategy, status, confidence, risk):
    with pytest.raises(ValueError):
        decision(selected_strategy=strategy, considered_strategies=(estimate(strategy=strategy),),
            expected_net_value_usd=1000000, quality_status=status, quality_confidence=confidence, quality_risk=risk)


@pytest.mark.parametrize("strategy", [Strategy.PRUNE_CONTEXT, Strategy.NATIVE_COMPACTION,
    Strategy.SEMANTIC_COMPRESSION, Strategy.MODEL_ROUTE])
def test_lossy_quality_floor_is_inclusive(strategy):
    d = decision(selected_strategy=strategy, quality_confidence=0.99,
        considered_strategies=(estimate(strategy=strategy),))
    assert d.quality_confidence == d.minimum_quality_confidence


@pytest.mark.parametrize("net", [0, -0.1])
def test_token_reduction_does_not_override_economics(net):
    with pytest.raises(ValueError):
        decision(expected_net_value_usd=net, considered_strategies=(estimate(expected_token_reduction=50000),))


def test_negative_estimate_can_be_considered_but_not_selected():
    e = estimate(expected_net_value_usd=-0.1)
    assert StrategyEstimate.from_json(e.to_json()) == e


def test_unknown_quality_estimate_is_not_silently_zero_risk():
    e = estimate(estimated_quality_failure_probability=None, expected_quality_loss_usd=None)
    assert e.expected_quality_loss_usd is None
    with pytest.raises(ValueError):
        estimate(estimated_quality_failure_probability=None, expected_quality_loss_usd=0.0)


@pytest.mark.parametrize("bad", [1.01, -0.01, float("nan"), True])
def test_estimate_probabilities_are_validated(bad):
    with pytest.raises((TypeError, ValueError)):
        estimate(estimated_quality_failure_probability=bad)


def test_selected_strategy_requires_estimate():
    with pytest.raises(ValueError):
        decision(considered_strategies=())


def test_enum_instances_required_in_python_constructors():
    with pytest.raises(TypeError):
        decision(selected_strategy="CACHE_ALIGN")


@pytest.mark.parametrize("field", ["raw_prompt", "raw_output", "api_key", "embedding", "prompt_hash"])
def test_unknown_content_fields_rejected_during_deserialization(field):
    data = features().to_dict()
    data[field] = "sensitive"
    with pytest.raises(ValueError):
        RequestFeatures.from_dict(data)


def test_explanation_cannot_carry_free_text():
    with pytest.raises(TypeError):
        decision(explanation=("user said sensitive content",))
    with pytest.raises(TypeError):
        decision(explanation="anything")


def test_nested_decision_decode_validates_safety():
    data = decision().to_dict()
    data["reason_code"] = "PRIVACY_POLICY_BLOCKED"
    with pytest.raises(ValueError):
        PlannerDecision.from_dict(data)
    data = decision().to_dict()
    data["considered_strategies"][0]["confidence"] = 2
    with pytest.raises(ValueError):
        PlannerDecision.from_dict(data)


def test_json_duplicate_keys_are_rejected():
    with pytest.raises(ValueError):
        PlannerDecision.from_json('{"selected_strategy":"STOP","selected_strategy":"RAW_FORWARD"}')


def test_request_id_is_uuid4():
    with pytest.raises(ValueError):
        features(request_id=uuid5(NAMESPACE_DNS, "example.org"))
    with pytest.raises(TypeError):
        features(request_id="customer-email")


def test_input_accounting_and_cache_consistency():
    with pytest.raises(ValueError):
        features(dynamic_tokens=9000)
    with pytest.raises(ValueError):
        features(duplicate_token_estimate=50001)
    with pytest.raises(ValueError):
        features(cache_eligible=False)
    assert features(cache_eligible=False, estimated_cache_hit_probability=0).cache_eligible is False


def test_long_context_pricing_round_trip_and_partial_configs_rejected():
    p = replace(pricing(), long_context_threshold_tokens=128000,
        long_context_input_cost_per_million=4, long_context_output_cost_per_million=20)
    assert ProviderPricing.from_json(p.to_json()) == p
    with pytest.raises(ValueError):
        replace(pricing(), long_context_input_cost_per_million=4)
    with pytest.raises(ValueError):
        replace(pricing(), long_context_threshold_tokens=0, long_context_input_cost_per_million=4)
    with pytest.raises(ValueError):
        replace(pricing(), currency="usd")


def test_capability_constraints():
    cap = ProviderCapabilities(provider="example", model="model-v1", supports_prompt_cache=False,
        supports_native_compaction=False, supports_streaming=True, supports_tools=False,
        supports_vision=False, context_window=128000, cache_minimum_tokens=0,
        cache_requires_exact_prefix=False)
    for changes in ({"context_window": 0}, {"cache_minimum_tokens": 1024},
        {"cache_requires_exact_prefix": True}, {"supports_tools": 1}):
        with pytest.raises((ValueError, TypeError)):
            replace(cap, **changes)


def test_no_op_and_raw_forward_contracts():
    d = decision(selected_strategy=Strategy.NO_OP, reason_code=ReasonCode.NO_MEANINGFUL_SAVING,
        expected_net_value_usd=0, considered_strategies=())
    assert PlannerDecision.from_json(d.to_json()) == d
    assert decision(selected_strategy=Strategy.RAW_FORWARD, reason_code=ReasonCode.EVALUATOR_FAILED).raw_forward_permitted
    with pytest.raises(ValueError):
        replace(d, raw_forward_permitted=False, fallback_action=FallbackAction.NONE)
    with pytest.raises(ValueError):
        decision(selected_strategy=Strategy.RAW_FORWARD, fallback_action=FallbackAction.NONE)


def test_decision_version_and_metadata_identifiers():
    with pytest.raises(ValueError):
        decision(decision_version="2.0")
    with pytest.raises(ValueError):
        features(provider="user supplied private sentence")


def test_defaults_disable_lossy_optimizations():
    p = default_policy()
    assert not p.allow_semantic_compression and not p.allow_model_routing and not p.allow_native_compaction
