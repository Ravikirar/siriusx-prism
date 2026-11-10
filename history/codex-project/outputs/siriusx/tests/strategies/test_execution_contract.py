from dataclasses import FrozenInstanceError, replace
from copy import deepcopy
import json
import pytest
from siriusx_optimizer import PrivacyStatus, ReasonCode, Strategy
from siriusx_optimizer.strategies import CacheAlignStrategy, ChunkPermissions, DeduplicateStrategy, ExecutionCode, ExecutionWarning, ModelRouteStrategy, NativeCompactionStrategy, NoOpStrategy, PruneContextStrategy, SemanticCompressionStrategy
from siriusx_optimizer.strategy_estimator import StrategyProjection
from siriusx_optimizer.tokenization import TokenCount
IMPLEMENTATIONS = [(Strategy.NO_OP, NoOpStrategy), (Strategy.CACHE_ALIGN, CacheAlignStrategy), (Strategy.DEDUPLICATE, DeduplicateStrategy), (Strategy.PRUNE_CONTEXT, PruneContextStrategy), (Strategy.NATIVE_COMPACTION, NativeCompactionStrategy), (Strategy.SEMANTIC_COMPRESSION, SemanticCompressionStrategy), (Strategy.MODEL_ROUTE, ModelRouteStrategy)]

def implementation(kind, native_adapter, compressor):
    if kind is NativeCompactionStrategy:
        return kind(native_adapter)
    if kind is SemanticCompressionStrategy:
        return kind(compressor)
    return kind()

@pytest.mark.parametrize('strategy,kind', IMPLEMENTATIONS)
def test_every_strategy_estimates_validates_and_executes(strategy, kind, make_case, native_adapter, compressor):
    request, context = make_case(strategy)
    original = deepcopy(request)
    executor = implementation(kind, native_adapter, compressor)
    assert executor.validate_preconditions(request, context).allowed
    projection = StrategyProjection(strategy=strategy, input_tokens=context.features.original_input_tokens, output_tokens=context.features.estimated_output_tokens, quality_failure_probability=0, quality_confidence=1, destination_route_allowed=True)
    estimate = executor.estimate(context.features, context.pricing, context.capabilities, context.policy, projection, target_pricing=context.destination_pricing, target_capabilities=context.destination_capabilities)
    assert estimate.strategy is strategy
    result = executor.execute(request, context)
    assert result.success and result.execution_latency_ms >= 0
    assert request == original
    assert result.actual_input_tokens is None
    assert result.diagnostics.estimated_input_tokens >= 0
    assert not result.diagnostics.tokenizer_exact
    assert ExecutionWarning.TOKEN_COUNT_ESTIMATED in result.warnings
    assert not hasattr(result, 'fallback_action') and (not hasattr(result, 'to_dict'))
    assert result.diagnostics.failure_reason is None
    if strategy in {Strategy.NO_OP, Strategy.CACHE_ALIGN}:
        assert result.transformed_request is request
    else:
        assert result.transformed_request is not request
        assert result.transformed_request['messages'] == request['messages']
        assert result.transformed_request['few_shot_examples'] == request['few_shot_examples']
        assert ExecutionWarning.EVALUATION_REQUIRED in result.warnings
    with pytest.raises(FrozenInstanceError):
        result.success = False

@pytest.mark.parametrize('strategy,kind', IMPLEMENTATIONS)
@pytest.mark.parametrize('case', ['blocked', 'unknown', 'raw_forbidden', 'destination_forbidden', 'wrong_selection', 'bypass', 'stale_features'])
def test_hard_preconditions_across_all_strategies(strategy, kind, case, make_case, native_adapter, compressor):
    request, context = make_case(strategy)
    if case in {'blocked', 'unknown'}:
        context = replace(context, features=replace(context.features, privacy_status=PrivacyStatus.BLOCKED if case == 'blocked' else PrivacyStatus.UNKNOWN))
        expected = ReasonCode.PRIVACY_POLICY_BLOCKED
    elif case == 'raw_forbidden':
        context = replace(context, features=replace(context.features, original_route_allowed=False))
        expected = ReasonCode.PROVIDER_ROUTE_FORBIDDEN
    elif case == 'destination_forbidden':
        context = replace(context, destination_route_allowed=False)
        expected = ReasonCode.PROVIDER_ROUTE_FORBIDDEN
    elif case == 'wrong_selection':
        _, other = make_case(Strategy.DEDUPLICATE if strategy is Strategy.NO_OP else Strategy.NO_OP)
        context = replace(context, decision=other.decision)
        expected = ReasonCode.POLICY_RESTRICTED
    elif case == 'bypass':
        context = replace(context, features=replace(context.features, user_bypass=True))
        expected = ReasonCode.POLICY_RESTRICTED
    else:
        request['retrieved_documents'][0]['content'] += 'Additional content invalidates original feature counts.'
        expected = ReasonCode.POLICY_RESTRICTED
    result = implementation(kind, native_adapter, compressor).execute(request, context)
    assert not result.success and result.transformed_request is None and (result.actual_input_tokens is None)
    assert result.diagnostics.code is ExecutionCode.PRECONDITION_FAILED
    assert result.diagnostics.failure_reason is expected
    assert native_adapter.calls == 0 and compressor.calls == 0

@pytest.mark.parametrize('strategy,kind', IMPLEMENTATIONS)
@pytest.mark.parametrize('case', ['unknown_fields_object', 'cyclic', 'bad_messages', 'bad_document', 'out_of_range_permissions', 'model_mismatch'])
def test_malformed_requests_fail_without_payload_errors(strategy, kind, case, make_case, native_adapter, compressor, caplog):
    request, context = make_case(strategy)
    secret = 'SECRET-गुप्त-🔐'
    if case == 'unknown_fields_object':
        request[secret] = object()
    elif case == 'cyclic':
        request[secret] = request
    elif case == 'bad_messages':
        request['messages'] = secret
    elif case == 'bad_document':
        request['retrieved_documents'][0]['content'] = {'secret': secret}
    elif case == 'out_of_range_permissions':
        context = replace(context, chunk_permissions=ChunkPermissions(protected_indices=frozenset({999})))
    else:
        request['model'] = secret
    result = implementation(kind, native_adapter, compressor).execute(request, context)
    assert not result.success and result.transformed_request is None
    assert secret not in repr(result) + result.diagnostics.to_json() + caplog.text

def test_noop_returns_exact_original_identity_and_order(make_case):
    request, context = make_case(Strategy.NO_OP)
    messages = request['messages']
    order = tuple(request)
    result = NoOpStrategy().execute(request, context)
    assert result.success and result.transformed_request is request
    assert result.transformed_request['messages'] is messages and tuple(request) == order

def test_actual_tokens_only_when_whole_request_counter_is_exact(make_case):
    request, context = make_case(Strategy.NO_OP)
    from legacy_fixtures import Fixture_test_execution_contract_Exact_121 as Exact
    result = NoOpStrategy().execute(request, replace(context, request_token_counter=Exact()))
    assert result.success and result.actual_input_tokens == 987
    assert result.diagnostics.tokenizer_exact
    assert ExecutionWarning.TOKEN_COUNT_ESTIMATED not in result.warnings

@pytest.mark.parametrize('counter_result', [12, {'tokens': 12}, None])
def test_invalid_request_counter_fails_closed(counter_result, make_case):
    request, context = make_case(Strategy.NO_OP)
    from legacy_fixtures import Fixture_test_execution_contract_BadCounter_133 as BadCounter
    result = NoOpStrategy().execute(request, replace(context, request_token_counter=BadCounter(_fixture_counter_result=counter_result)))
    assert not result.success

def test_projection_for_other_strategy_rejected(make_case):
    _, c = make_case(Strategy.NO_OP)
    projection = StrategyProjection(strategy=Strategy.DEDUPLICATE, input_tokens=100, output_tokens=20)
    with pytest.raises(ValueError):
        NoOpStrategy().estimate(c.features, c.pricing, c.capabilities, c.policy, projection)

@pytest.mark.parametrize('strategy,kind', IMPLEMENTATIONS[2:])
def test_diagnostics_never_serialize_raw_content(strategy, kind, make_case, native_adapter, compressor, caplog, capsys):
    request, context = make_case(strategy)
    secret = 'SECRET_गुप्त_🔐'
    request['Authorization'] = secret
    request['messages'][-1]['content'] += secret
    request, context = make_case(strategy, request=request)
    result = implementation(kind, native_adapter, compressor).execute(request, context)
    assert result.success
    exported = repr(result) + result.diagnostics.to_json() + caplog.text + str(capsys.readouterr())
    assert secret not in exported and json.dumps(secret)[1:-1] not in exported

def test_exact_counter_capacity_failure_is_not_a_fallback_decision(make_case):
    request, context = make_case(Strategy.DEDUPLICATE)
    from legacy_fixtures import Fixture_test_execution_contract_Huge_164 as Huge
    result = DeduplicateStrategy().execute(request, replace(context, request_token_counter=Huge()))
    assert not result.success and result.diagnostics.failure_reason is ReasonCode.TOKEN_LIMIT_EXCEEDED

def test_observed_strategy_latency_limit_is_enforced(make_case, monkeypatch):
    request, context = make_case(Strategy.DEDUPLICATE)
    import siriusx_optimizer.strategies.base as module
    ticks = iter((0, 20, 20))
    monkeypatch.setattr(module, 'perf_counter', lambda: next(ticks))
    result = DeduplicateStrategy().execute(request, context)
    assert not result.success and result.diagnostics.failure_reason is ReasonCode.LATENCY_BUDGET_EXCEEDED

def test_execution_decision_must_match_a_normalized_considered_estimate(make_case):
    request, context = make_case(Strategy.DEDUPLICATE)
    altered = replace(context.decision, expected_net_value_usd=context.decision.expected_net_value_usd * 2)
    result = DeduplicateStrategy().execute(request, replace(context, decision=altered))
    assert not result.success and result.diagnostics.failure_reason is ReasonCode.POLICY_RESTRICTED

@pytest.mark.parametrize('strategy,kind', IMPLEMENTATIONS)
def test_current_payload_bypass_is_not_overridden_by_earlier_features(strategy, kind, make_case, native_adapter, compressor):
    request, context = make_case(strategy)
    request['optimization']['bypass'] = True
    result = implementation(kind, native_adapter, compressor).execute(request, context)
    assert not result.success and result.diagnostics.failure_reason is ReasonCode.POLICY_RESTRICTED

@pytest.mark.parametrize('strategy,kind', [(Strategy.MODEL_ROUTE, ModelRouteStrategy), (Strategy.SEMANTIC_COMPRESSION, SemanticCompressionStrategy)])
def test_current_request_can_revoke_lossy_permission(strategy, kind, make_case, native_adapter, compressor):
    request, context = make_case(strategy)
    request['optimization']['allow_model_routing' if strategy is Strategy.MODEL_ROUTE else 'allow_semantic_compression'] = False
    assert not implementation(kind, native_adapter, compressor).execute(request, context).success
