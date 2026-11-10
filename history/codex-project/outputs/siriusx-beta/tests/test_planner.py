"""Pure planner boundaries, hard-gate precedence, and deterministic selection."""
from dataclasses import replace
from decimal import Decimal
import builtins
import inspect
import logging
from itertools import product

import pytest

from siriusx_optimizer import CacheImpact, FallbackAction, PlannerDecision, PrivacyStatus, ReasonCode, Strategy, StrategyEstimate
from siriusx_optimizer.planner import fallback_decision, plan_request
from siriusx_optimizer.strategy_estimator import StrategyProjection, estimate_strategy
from test_strategy_matrix import candidate, caps, features, policy, prices


def test_signature_is_five_typed_metadata_inputs():
    signature = inspect.signature(plan_request)
    assert tuple(signature.parameters) == ("features", "pricing", "capabilities", "policy", "candidates")


def test_repeatable_pure_output_and_no_input_mutation():
    f, p = features(), policy()
    candidates = (candidate(f, p), candidate(f, p, strategy=Strategy.DEDUPLICATE, input_tokens=10000))
    before = tuple(c.to_json() for c in candidates)
    outputs = [plan_request(f, prices(), caps(), p, candidates).to_json() for _ in range(3)]
    assert outputs[0] == outputs[1] == outputs[2]
    assert before == tuple(c.to_json() for c in candidates)
    assert PlannerDecision.from_json(outputs[0]).explanation_text


@pytest.mark.parametrize("privacy,bypass", list(product(PrivacyStatus, [False, True])))
def test_privacy_precedes_bypass_and_cost_computation(privacy, bypass, monkeypatch):
    if privacy is PrivacyStatus.ALLOWED:
        return
    import siriusx_optimizer.planner as module
    def forbidden(*args):
        pytest.fail("Pricing was consulted before privacy gate")
    monkeypatch.setattr(module, "original_cost", forbidden)
    result = plan_request(features(privacy_status=privacy, user_bypass=bypass), prices(), caps(), policy())
    assert result.selected_strategy is Strategy.STOP
    assert result.reason_code is ReasonCode.PRIVACY_POLICY_BLOCKED


def test_forbidden_candidate_route_stops_before_bypass():
    f, p = features(user_bypass=True), policy()
    result = plan_request(f, prices(), caps(), p, (candidate(f, p, destination_route_allowed=False),))
    assert result.selected_strategy is Strategy.STOP and result.reason_code is ReasonCode.PROVIDER_ROUTE_FORBIDDEN


@pytest.mark.parametrize("reason", [ReasonCode.OPTIMIZER_FAILED, ReasonCode.COMPRESSOR_FAILED,
    ReasonCode.EVALUATOR_FAILED, ReasonCode.QUALITY_BELOW_FLOOR, ReasonCode.PRIVACY_POLICY_BLOCKED,
    ReasonCode.PROVIDER_ROUTE_FORBIDDEN])
@pytest.mark.parametrize("route_allowed", [False, True])
def test_explicit_failure_fallback_matrix(reason, route_allowed):
    f = features(original_route_allowed=route_allowed)
    result = fallback_decision(f, prices(), caps(), policy(), reason)
    permitted = route_allowed and reason not in {ReasonCode.PRIVACY_POLICY_BLOCKED, ReasonCode.PROVIDER_ROUTE_FORBIDDEN}
    assert result.selected_strategy is (Strategy.RAW_FORWARD if permitted else Strategy.STOP)
    assert result.fallback_action is (FallbackAction.RAW_FORWARD if permitted else FallbackAction.STOP)
    assert result.raw_forward_permitted is permitted


def test_fallback_policy_permissions_cannot_be_overridden():
    f = features()
    assert fallback_decision(f, prices(), caps(), policy(raw_fallback_allowed=False), ReasonCode.EVALUATOR_FAILED).selected_strategy is Strategy.STOP
    assert fallback_decision(f, prices(), caps(), policy(fail_open_on_optimizer_error=False), ReasonCode.OPTIMIZER_FAILED).selected_strategy is Strategy.STOP


def test_selected_strategy_can_have_no_raw_fallback_when_policy_disables_it():
    f, p = features(), policy(raw_fallback_allowed=False)
    result = plan_request(f, prices(), caps(), p, (candidate(f, p),))
    assert result.selected_strategy is Strategy.PRUNE_CONTEXT
    assert result.fallback_action is FallbackAction.NONE and not result.raw_forward_permitted


@pytest.mark.parametrize("strategy", [Strategy.PRUNE_CONTEXT, Strategy.SEMANTIC_COMPRESSION, Strategy.NATIVE_COMPACTION])
def test_high_stakes_lossy_strategies_require_explicit_permission(strategy):
    f, p = features(high_stakes=True), policy()
    c = candidate(f, p, strategy=strategy)
    assert plan_request(f, prices(), caps(), p, (c,)).selected_strategy is Strategy.NO_OP
    assert plan_request(f, prices(), caps(), replace(p, allow_high_stakes_lossy_optimization=True), (c,)).selected_strategy is strategy


def test_high_stakes_exact_deduplication_and_verified_lossless_native_compaction():
    f, p = features(high_stakes=True), policy()
    for c in (candidate(f, p, strategy=Strategy.DEDUPLICATE),
              candidate(f, p, strategy=Strategy.NATIVE_COMPACTION, native_compaction_lossless=True)):
        assert plan_request(f, prices(), caps(), p, (c,)).selected_strategy is c.strategy


def test_pruning_and_native_compaction_policy_and_capability_restrictions():
    f, p = features(), policy()
    assert plan_request(f, prices(), caps(), replace(p, allow_context_pruning=False), (candidate(f, p),)).selected_strategy is Strategy.NO_OP
    c = candidate(f, p, strategy=Strategy.NATIVE_COMPACTION)
    assert plan_request(f, prices(), caps(supports_native_compaction=False), p, (c,)).selected_strategy is Strategy.NO_OP
    assert plan_request(replace(f, native_compaction_available=False), prices(), caps(), p, (c,)).selected_strategy is Strategy.NO_OP


def test_safe_candidate_wins_even_when_other_candidate_fails_quality():
    f, p = features(), policy()
    result = plan_request(f, prices(), caps(), p, (candidate(f, p, quality_confidence=0.5),
        candidate(f, p, strategy=Strategy.DEDUPLICATE)))
    assert result.selected_strategy is Strategy.DEDUPLICATE


def test_economics_is_recomputed_and_overheads_are_not_ignored():
    f, p = features(), policy()
    c = candidate(f, p, compressor_cost_usd=0.03, infrastructure_cost_usd=0.02,
        added_latency_ms=10, latency_cost_per_ms_usd=0.002)
    forged = replace(c, expected_net_value_usd=999999, estimated_total_cost_usd=0)
    result = plan_request(f, prices(), caps(), p, (forged,))
    assert result.selected_strategy is Strategy.NO_OP
    assert result.considered_strategies[0].expected_net_value_usd == pytest.approx(-0.01)


def test_customer_failure_cost_changes_recomputed_value():
    f, p = features(), policy(quality_failure_cost_usd=1)
    c = candidate(f, p, quality_failure_probability=0.1)
    # Upstream estimate may have used a different customer's failure cost.
    result = plan_request(f, prices(), caps(), replace(p, quality_failure_cost_usd=10), (c,))
    assert result.selected_strategy is Strategy.NO_OP
    assert result.considered_strategies[0].expected_quality_loss_usd == 1


def test_absolute_percentage_and_latency_boundaries_are_inclusive():
    f, p = features(estimated_output_tokens=0), policy(minimum_net_saving_usd=0.06,
        minimum_net_saving_percent=60, max_added_latency_ms=100)
    c = candidate(f, p, added_latency_ms=100)
    assert plan_request(f, prices(), caps(), p, (c,)).selected_strategy is Strategy.PRUNE_CONTEXT
    for blocked in (replace(p, minimum_net_saving_usd=0.060001), replace(p, minimum_net_saving_percent=60.001),
        replace(p, max_added_latency_ms=99.999)):
        assert plan_request(f, prices(), caps(), blocked, (c,)).selected_strategy is Strategy.NO_OP


def test_zero_value_never_optimizes_even_with_zero_margins():
    f, p = features(), policy(minimum_net_saving_usd=0, minimum_net_saving_percent=0)
    c = candidate(f, p, input_tokens=50000)
    assert plan_request(f, prices(), caps(), p, (c,)).selected_strategy is Strategy.NO_OP


def test_ties_are_independent_of_candidate_order():
    f, p = features(), policy()
    a, b = candidate(f, p), candidate(f, p, strategy=Strategy.DEDUPLICATE)
    result1 = plan_request(f, prices(), caps(), p, (a, b))
    result2 = plan_request(f, prices(), caps(), p, (b, a))
    assert result1.selected_strategy is result2.selected_strategy is Strategy.DEDUPLICATE


def test_model_routing_requires_destination_identity_permission_and_capacity():
    f, p = features(), policy()
    c = candidate(f, p, strategy=Strategy.MODEL_ROUTE, input_tokens=50000, destination_route_allowed=True,
        target_pricing=prices(provider="OTHER", model="CHEAPER", input_cost_per_million=1),
        target_capabilities=caps(provider="OTHER", model="CHEAPER"))
    result = plan_request(f, prices(), caps(), p, (c,))
    assert result.selected_strategy is Strategy.MODEL_ROUTE
    assert result.target_provider == "OTHER" and result.target_model == "CHEAPER"
    for change in ({"destination_route_allowed": None}, {"destination_context_window": None},
                   {"destination_context_window": 1000}):
        assert plan_request(f, prices(), caps(), p, (replace(c, **change),)).selected_strategy is Strategy.NO_OP


def test_context_limit_prevents_raw_fallback_and_overlarge_candidates():
    f, p = features(), policy()
    limited = caps(context_window=10000, cache_minimum_tokens=1024)
    assert plan_request(f, prices(), limited, p).selected_strategy is Strategy.STOP
    assert fallback_decision(f, prices(), limited, p, ReasonCode.OPTIMIZER_FAILED).selected_strategy is Strategy.STOP
    c = replace(candidate(f, p), estimated_input_tokens=300000)
    result = plan_request(f, prices(), caps(), p, (c,))
    assert result.selected_strategy is Strategy.NO_OP
    assert ReasonCode.TOKEN_LIMIT_EXCEEDED in result.explanation


def test_bypass_does_not_depend_on_optimizer_pricing_success(monkeypatch):
    import siriusx_optimizer.planner as module
    def failure(*args):
        raise RuntimeError("SECRET_PRICING_ERROR")
    monkeypatch.setattr(module, "original_cost", failure)
    result = plan_request(features(user_bypass=True), prices(), caps(), policy(raw_fallback_allowed=False))
    assert result.selected_strategy is Strategy.RAW_FORWARD
    assert result.reason_code is ReasonCode.USER_BYPASS_REQUESTED


def test_no_raw_data_or_arbitrary_failure_objects_are_accepted():
    with pytest.raises(TypeError):
        plan_request({"messages": ["SECRET_RAW"]}, prices(), caps(), policy())
    with pytest.raises(TypeError):
        plan_request(features(), prices(), caps(), policy(), ("SECRET_RAW",))
    with pytest.raises(ValueError):
        fallback_decision(features(), prices(), caps(), policy(), RuntimeError("SECRET"))


def test_no_io_logging_randomness_or_telemetry(monkeypatch):
    f, p = features(), policy()
    c = candidate(f, p)
    def forbidden(*args, **kwargs):
        pytest.fail("Pure planner performed I/O or logging")
    monkeypatch.setattr(builtins, "open", forbidden)
    monkeypatch.setattr(logging.Logger, "_log", forbidden)
    assert plan_request(f, prices(), caps(), p, (c,)).selected_strategy is Strategy.PRUNE_CONTEXT


def test_estimator_retains_unknown_quality_and_validates_metadata():
    f, p = features(), policy()
    c = estimate_strategy(f, prices(), caps(), p, StrategyProjection(strategy=Strategy.SEMANTIC_COMPRESSION,
        input_tokens=20000, output_tokens=1000))
    assert c.expected_net_value_usd is None and c.expected_quality_loss_usd is None
    assert StrategyEstimate.from_json(c.to_json()) == c
    with pytest.raises(ValueError):
        estimate_strategy(f, prices(), caps(), p, StrategyProjection(strategy=Strategy.MODEL_ROUTE,
            input_tokens=50000, output_tokens=1000))
    with pytest.raises(ValueError):
        StrategyProjection(strategy=Strategy.PRUNE_CONTEXT, input_tokens=10, output_tokens=0,
            native_compaction_lossless=True)


def test_unpriced_decisions_distinguish_unknown_costs_from_free_requests(monkeypatch):
    blocked = plan_request(features(privacy_status=PrivacyStatus.BLOCKED), prices(), caps(), policy())
    assert not blocked.cost_estimates_available
    assert "unavailable" in blocked.explanation_text
    free = plan_request(features(), prices(input_cost_per_million=0, output_cost_per_million=0), caps(), policy())
    assert free.cost_estimates_available and free.expected_cost_before_usd == 0
    import siriusx_optimizer.planner as module
    def failure(*args):
        raise RuntimeError("SECRET_ERROR")
    monkeypatch.setattr(module, "original_cost", failure)
    failed = plan_request(features(), prices(), caps(), policy())
    assert not failed.cost_estimates_available and failed.selected_strategy is Strategy.RAW_FORWARD


def test_same_strategy_tie_is_resolved_by_metadata_not_input_order():
    f, p = features(), policy()
    a = candidate(f, p, quality_confidence=0.99)
    b = candidate(f, p, quality_confidence=1.0)
    outputs = [plan_request(f, prices(), caps(), p, order) for order in ((a, b), (b, a))]
    assert outputs[0].quality_confidence == outputs[1].quality_confidence
    assert outputs[0].expected_net_value_usd == outputs[1].expected_net_value_usd


def test_unknown_net_value_backward_compatible_contract_and_metadata_defaults():
    f, p = features(), policy()
    c = candidate(f, p)
    old = c.to_dict()
    for field in ("estimated_infrastructure_cost_usd", "estimated_latency_penalty_usd", "estimated_total_cost_usd",
        "target_provider", "target_model", "destination_route_allowed", "destination_context_window",
        "estimated_input_tokens", "estimated_output_tokens", "native_compaction_lossless"):
        del old[field]
    assert StrategyEstimate.from_dict(old).estimated_infrastructure_cost_usd == 0
    decision = plan_request(f, prices(), caps(), p, (c,))
    assert PlannerDecision.from_json(decision.to_json()) == decision
