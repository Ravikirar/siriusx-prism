from dataclasses import replace
import pytest
from siriusx_optimizer import FallbackAction, PrivacyStatus, QualityStatus, ReasonCode, SemanticCheck, SemanticSummary, Strategy, evaluate_representation, resolve_evaluation
from test_strategy_matrix import features, prices, caps, policy

def gate(result, **changes):
    return resolve_evaluation(result, changes.get('features', features()), prices(), caps(), changes.get('policy', policy()), destination_route_allowed=changes.get('destination', True))

@pytest.mark.parametrize('original,optimized,kwargs', [('50', '500', {}), ('include', 'exclude', {}), ('must', 'may', {}), ('{"a":1}', '{broken', {'require_json_structure': True}), ('{{protected}}', 'removed', {}), ('```py\nf()\n```', '```py\ng()\n```', {'promises_code_integrity': True}), ('Acme', 'Company', {'protected_entities': ('Acme',)})])
@pytest.mark.parametrize('raw_allowed', [True, False])
def test_required_corruptions_never_send_optimized(original, optimized, kwargs, raw_allowed):
    result = evaluate_representation(original, optimized, **kwargs)
    assert result.status is QualityStatus.FAIL
    outcome = gate(result, features=features(original_route_allowed=raw_allowed))
    assert not outcome.use_optimized
    assert outcome.fallback_action is (FallbackAction.RAW_FORWARD if raw_allowed else FallbackAction.STOP)
    assert outcome.fallback_decision.selected_strategy is (Strategy.RAW_FORWARD if raw_allowed else Strategy.STOP)

@pytest.mark.parametrize('privacy', list(PrivacyStatus))
@pytest.mark.parametrize('route', [True, False])
def test_evaluator_failure_rechecks_current_privacy(privacy, route):
    from legacy_fixtures import Fixture_test_fallback_Broken_33 as Broken
    result = evaluate_representation('long text', 'short', semantic_evaluator=Broken())
    outcome = gate(result, features=features(privacy_status=privacy, original_route_allowed=route))
    allowed = privacy is PrivacyStatus.ALLOWED and route
    assert outcome.fallback_action is (FallbackAction.RAW_FORWARD if allowed else FallbackAction.STOP)
    if allowed:
        assert outcome.reason_code is ReasonCode.EVALUATOR_FAILED
    assert 'PRIVATE_FAILURE' not in outcome.to_json()

def test_pass_accepts_only_with_current_allowed_routes():
    result = evaluate_representation('same', 'same')
    assert gate(result).use_optimized
    for changes in ({'destination': False}, {'features': features(privacy_status=PrivacyStatus.BLOCKED)}, {'features': features(original_route_allowed=False)}):
        outcome = gate(result, **changes)
        assert not outcome.use_optimized and outcome.fallback_action is FallbackAction.STOP

def test_policy_can_disallow_raw_fallback():
    result = evaluate_representation('50', '500')
    assert gate(result, policy=policy(raw_fallback_allowed=False)).fallback_action is FallbackAction.STOP

@pytest.mark.parametrize('status,confidence,summary', [(QualityStatus.UNKNOWN, None, SemanticSummary.INCONCLUSIVE), (QualityStatus.WARN, 0.99, SemanticSummary.INCONCLUSIVE), (QualityStatus.PASS, 0.1, SemanticSummary.VERIFIED)])
def test_unknown_warn_or_low_confidence_withholds_optimization(status, confidence, summary):
    from legacy_fixtures import Fixture_test_fallback_Plugin_65 as Plugin
    result = evaluate_representation('hello there', 'hello', semantic_evaluator=Plugin(_fixture_confidence=confidence, _fixture_status=status, _fixture_summary=summary))
    outcome = gate(result)
    assert not outcome.use_optimized
    assert outcome.reason_code is ReasonCode.QUALITY_BELOW_FLOOR
    assert outcome.fallback_action is FallbackAction.RAW_FORWARD

def test_hallucination_provenance_failure_routes_safely():
    from test_provenance import fact
    from siriusx_optimizer import SourceType, VerificationStatus
    claim = fact()
    promoted = replace(claim, source_type=SourceType.TOOL, verification_status=VerificationStatus.VERIFIED)
    result = evaluate_representation(claim.value, claim.value, original_facts=(claim,), optimized_facts=(promoted,))
    assert not gate(result).use_optimized
    assert gate(result).fallback_action is FallbackAction.RAW_FORWARD
    assert gate(result, features=features(original_route_allowed=False)).fallback_action is FallbackAction.STOP
