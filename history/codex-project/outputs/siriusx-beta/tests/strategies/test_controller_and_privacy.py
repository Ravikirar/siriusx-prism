from dataclasses import replace
import pytest
from siriusx_optimizer import FallbackAction, FallbackController, PrivacyStatus, QualityStatus, ReasonCode, Strategy, evaluate_representation
from siriusx_optimizer.strategies import DeduplicateStrategy, ModelRouteStrategy, NoOpStrategy, SemanticCompressionStrategy

def resolve(result, context, *, evaluation=None, destination=True):
    return FallbackController().handle_execution(result, context.features, context.pricing, context.capabilities, context.policy, destination_route_allowed=destination, evaluation=evaluation)

@pytest.mark.parametrize('privacy', list(PrivacyStatus))
@pytest.mark.parametrize('route', [True, False])
@pytest.mark.parametrize('kind', ['optimizer', 'compressor'])
def test_controller_applies_frozen_rules_for_execution_failure(privacy, route, kind, make_case, caplog):
    strategy = Strategy.SEMANTIC_COMPRESSION if kind == 'compressor' else Strategy.NO_OP
    request, context = make_case(strategy)
    secret = 'SECRET-गुप्त-🔐'
    if kind == 'compressor':
        from legacy_fixtures import Fixture_test_controller_and_privacy_Broken_22 as Broken
        result = SemanticCompressionStrategy(Broken(_fixture_secret=secret)).execute(request, context)
    else:
        from legacy_fixtures import Fixture_test_controller_and_privacy_BrokenCounter_27 as BrokenCounter
        result = NoOpStrategy().execute(request, replace(context, request_token_counter=BrokenCounter(_fixture_secret=secret)))
    assert not result.success and result.transformed_request is None
    context = replace(context, features=replace(context.features, privacy_status=privacy, original_route_allowed=route))
    outcome = resolve(result, context)
    permitted = privacy is PrivacyStatus.ALLOWED and route
    assert outcome.fallback_action is (FallbackAction.RAW_FORWARD if permitted else FallbackAction.STOP)
    assert not outcome.use_optimized
    assert secret not in result.diagnostics.to_json() + outcome.to_json() + caplog.text

def test_failure_controller_respects_policy_and_current_destination(make_case):
    request, context = make_case(Strategy.SEMANTIC_COMPRESSION)
    from legacy_fixtures import Fixture_test_controller_and_privacy_Broken_42 as Broken
    result = SemanticCompressionStrategy(Broken()).execute(request, context)
    assert resolve(result, replace(context, policy=replace(context.policy, raw_fallback_allowed=False))).fallback_action is FallbackAction.STOP
    assert resolve(result, context, destination=False).fallback_action is FallbackAction.STOP

def test_strategy_never_selects_fallback_itself(make_case, monkeypatch):
    import siriusx_optimizer.planner as planner
    import siriusx_optimizer.fallback as controller
    monkeypatch.setattr(planner, 'fallback_decision', lambda *args: pytest.fail('Strategy cannot choose fallback'))
    monkeypatch.setattr(controller, 'fallback_decision', lambda *args: pytest.fail('Strategy cannot choose fallback'))
    request, context = make_case(Strategy.SEMANTIC_COMPRESSION)
    from legacy_fixtures import Fixture_test_controller_and_privacy_Broken_56 as Broken
    result = SemanticCompressionStrategy(Broken()).execute(request, context)
    assert not result.success and (not hasattr(result, 'fallback_action'))

def test_success_without_evaluation_is_not_authorization_to_send(make_case):
    request, context = make_case(Strategy.DEDUPLICATE)
    result = DeduplicateStrategy().execute(request, context)
    assert result.success
    outcome = resolve(result, context)
    assert not outcome.use_optimized and outcome.fallback_action is FallbackAction.RAW_FORWARD

def test_post_compression_numeric_corruption_rejected_by_controller(make_case):
    request, _ = make_case(Strategy.SEMANTIC_COMPRESSION)
    request['retrieved_documents'][0]['content'] = 'Acme budget is 50.'
    request, context = make_case(Strategy.SEMANTIC_COMPRESSION, request=request)
    from legacy_fixtures import Fixture_test_controller_and_privacy_Bad_75 as Bad
    result = SemanticCompressionStrategy(Bad()).execute(request, context)
    assert result.success
    evaluation = evaluate_representation(request['retrieved_documents'][0]['content'], result.transformed_request['retrieved_documents'][0]['content'])
    assert evaluation.status is QualityStatus.FAIL
    assert resolve(result, context, evaluation=evaluation).fallback_action is FallbackAction.RAW_FORWARD
    assert resolve(result, replace(context, features=replace(context.features, original_route_allowed=False)), evaluation=evaluation).fallback_action is FallbackAction.STOP

def test_evaluated_success_still_rechecks_current_privacy(make_case):
    request, context = make_case(Strategy.MODEL_ROUTE)
    result = ModelRouteStrategy().execute(request, context)
    evaluation = evaluate_representation(request['messages'][-1]['content'], result.transformed_request['messages'][-1]['content'])
    assert resolve(result, context, evaluation=evaluation).use_optimized
    outcome = resolve(result, replace(context, features=replace(context.features, privacy_status=PrivacyStatus.BLOCKED)), evaluation=evaluation)
    assert not outcome.use_optimized and outcome.fallback_action is FallbackAction.STOP

def test_raw_execution_result_is_refused_by_all_telemetry_sinks(make_case, tmp_path):
    from siriusx_optimizer import NullTelemetrySink, InMemoryTelemetrySink, JSONLineMetadataSink, TelemetryRejected
    request, context = make_case(Strategy.NO_OP)
    request['Authorization'] = 'SYNTHETIC_SECRET_🔐'
    result = NoOpStrategy().execute(request, context)
    assert result.success
    sinks = (NullTelemetrySink(), InMemoryTelemetrySink(), JSONLineMetadataSink(tmp_path / 'metadata.jsonl'))
    for sink in sinks:
        with pytest.raises(TelemetryRejected) as error:
            sink.write(result)
        assert 'SYNTHETIC_SECRET' not in str(error.value)
    assert not (tmp_path / 'metadata.jsonl').exists()
