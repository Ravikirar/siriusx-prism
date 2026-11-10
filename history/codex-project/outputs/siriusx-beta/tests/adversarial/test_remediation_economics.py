from copy import deepcopy
from dataclasses import replace
from decimal import Decimal
import json
import pytest
from fastapi.testclient import TestClient
from siriusx_optimizer import AnalysisContext, PrivacyStatus, Strategy, ReasonCode, analyze_request, plan_request
from siriusx_optimizer.fallback import FallbackController
from siriusx_optimizer.post_execution import ExecutionObservation, revalidate_economics
from siriusx_optimizer.strategy_estimator import StrategyProjection, estimate_strategy, original_cost
from siriusx_optimizer.strategies import ExecutionContext, SemanticCompressionStrategy, ChunkPermissions
from siriusx_optimizer.strategies.semantic_compression import CompressorOutput
from siriusx_optimizer.structure import inspect_structure
from siriusx_optimizer.tokenization import HeuristicTokenCounter, TokenCount
from .conftest import AUDIT_AUTH, profitable_candidate
from .test_known_blockers import ExplicitTestEvaluator
from siriusx_optimizer.strategies.base import StrategyExecutionResult, ExecutionDiagnostics, ExecutionCode

def case(economic_case, *, threshold=0, percent=0, latency_rate=0, stable=False):
    _, price, caps, policy = economic_case
    policy = replace(policy, minimum_net_saving_usd=threshold, minimum_net_saving_percent=percent)
    request = {'model': 'MODEL', 'messages': [{'role': 'system', 'content': 'Invariant.'}, {'role': 'user', 'content': 'Summarize.'}], 'optimization': {'allow_semantic_compression': True}, 'retrieved_documents': [{'content': 'Safe source evidence. ' * 400}]}
    if stable:
        request['messages'][0]['content'] = 'Static invariant. ' * 10000
    features = analyze_request(request, capabilities=caps, policy=policy, context=AnalysisContext(privacy_status=PrivacyStatus.ALLOWED, original_route_allowed=True, estimated_output_tokens=20, estimated_cache_hit_probability=1 if stable else 0))
    projection = StrategyProjection(strategy=Strategy.SEMANTIC_COMPRESSION, input_tokens=max(1, features.original_input_tokens // 4), output_tokens=20, quality_failure_probability=0, quality_confidence=1, added_latency_ms=1, latency_cost_per_ms_usd=latency_rate, cacheable_input_tokens=min(features.stable_prefix_tokens, features.original_input_tokens // 4) if stable else 0, cache_hit_probability=1 if stable else 0)
    estimate = estimate_strategy(features, price, caps, policy, projection)
    decision = plan_request(features, price, caps, policy, (estimate,))
    assert decision.selected_strategy is Strategy.SEMANTIC_COMPRESSION
    context = ExecutionContext(decision=decision, features=features, pricing=price, capabilities=caps, policy=policy, destination_route_allowed=True, chunk_permissions=ChunkPermissions(compress_indices=frozenset({0})))
    return (request, context)

def revise(original, candidate, context, *, elapsed=1, observation=ExecutionObservation(), exact=None):
    metadata = inspect_structure(candidate, HeuristicTokenCounter())
    count = TokenCount(estimated_token_count=metadata.input_tokens if exact is None else exact, tokenizer_confidence=metadata.tokenizer_confidence if exact is None else 1, exact=exact is not None)
    return revalidate_economics(original, candidate, context, metadata, count, elapsed, observation)

@pytest.mark.parametrize('mode', ['expansion', 'cost', 'latency', 'absolute', 'percent', 'positive'])
def test_post_execution_full_economic_thresholds(mode, economic_case):
    request, context = case(economic_case, threshold=0.0001 if mode == 'absolute' else 0, percent=50 if mode == 'percent' else 0, latency_rate=0.0001 if mode == 'latency' else 0)
    candidate = deepcopy(request)
    candidate['retrieved_documents'][0]['content'] *= 3 if mode == 'expansion' else 1
    if mode in {'absolute', 'percent'}:
        candidate['retrieved_documents'][0]['content'] = request['retrieved_documents'][0]['content'][:-4]
    elif mode != 'expansion':
        candidate['retrieved_documents'][0]['content'] = 'Safe source evidence.'
    observed = ExecutionObservation(compressor_cost_usd=1 if mode == 'cost' else None)
    result = revise(request, candidate, context, elapsed=100 if mode == 'latency' else 1, observation=observed)
    assert result.eligible is (mode == 'positive')
    if mode in {'absolute', 'percent'}:
        assert result.reason_code is ReasonCode.POST_EXEC_SAVING_BELOW_THRESHOLD
    elif mode != 'positive':
        assert result.reason_code is ReasonCode.POST_EXEC_NET_VALUE_NEGATIVE
    assert 'Safe source evidence' not in result.to_json()

def test_token_reduction_cache_loss_is_not_double_counted(economic_case):
    request, context = case(economic_case, stable=True)
    candidate = deepcopy(request)
    candidate['messages'][0]['content'] = request['messages'][0]['content'][:85000]
    result = revise(request, candidate, context)
    assert result.input_tokens < context.features.original_input_tokens
    assert not result.eligible and result.cache_discount_destroyed_usd > 0
    assert result.total_cost_usd == pytest.approx(result.target_cost_usd + result.compressor_cost_usd + result.infrastructure_cost_usd + result.latency_penalty_usd + result.quality_loss_usd)

def test_exact_count_overrides_heuristic_and_no_invented_exact_cache_credit(economic_case):
    request, context = case(economic_case)
    candidate = deepcopy(request)
    candidate['retrieved_documents'][0]['content'] = 'Short.'
    result = revise(request, candidate, context, exact=context.features.original_input_tokens * 2)
    assert result.tokenizer_exact and (not result.eligible)

@pytest.mark.parametrize('permitted', [True, False])
def test_measured_compressor_cost_prevents_use_and_current_route_controls_fallback(economic_case, permitted):
    request, context = case(economic_case)
    from legacy_fixtures import Fixture_test_remediation_economics_Compressor_87 as Compressor
    result = SemanticCompressionStrategy(Compressor()).execute(request, context)
    assert result.success and (not result.diagnostics.revised_economics.eligible)
    gate = FallbackController().handle_execution(result, replace(context.features, original_route_allowed=permitted), context.pricing, context.capabilities, context.policy, destination_route_allowed=True)
    assert not gate.use_optimized
    assert gate.fallback_action.value == ('RAW_FORWARD' if permitted else 'STOP')

@pytest.mark.parametrize('mode', ['expand', 'measured_cost', 'positive'])
def test_gateway_economic_checkpoint_before_evaluator(mode, adversarial_gateway, audit_payload):
    from legacy_fixtures import Fixture_test_remediation_economics_Compressor_100 as Compressor
    from legacy_fixtures import Fixture_test_remediation_economics_Evaluator_105 as Evaluator
    evaluator = Evaluator()
    app, _, sent = adversarial_gateway(candidates='callback_fixtures:semantic_candidates', executors=(SemanticCompressionStrategy(Compressor(_fixture_mode=mode)),), evaluator=evaluator, permissions=ChunkPermissions(compress_indices=frozenset({0})))
    with TestClient(app) as client:
        response = client.post('/v1/chat/completions', headers={'authorization': AUDIT_AUTH}, json=audit_payload)
    assert response.status_code == 200 and len(sent) == 1
    assert evaluator.calls == int(mode == 'positive')
    forwarded = json.loads(sent[0].content)
    assert (forwarded == audit_payload) is (mode != 'positive')

def test_gateway_recounts_overridden_executor_and_does_not_trust_claimed_tokens(adversarial_gateway, audit_payload):
    from legacy_fixtures import Fixture_test_remediation_economics_Miscounted_122 as Miscounted
    app, _, sent = adversarial_gateway(candidates='callback_fixtures:semantic_candidates', executors=(Miscounted(),), evaluator=ExplicitTestEvaluator(), permissions=ChunkPermissions(compress_indices=frozenset({0})))
    with TestClient(app) as client:
        response = client.post('/v1/chat/completions', headers={'authorization': AUDIT_AUTH}, json=audit_payload)
    assert response.status_code == 200 and json.loads(sent[0].content) == audit_payload

def test_controller_requires_revised_economics_even_with_quality_pass(economic_case):
    request, context = case(economic_case)
    result = StrategyExecutionResult(success=True, transformed_request=request, actual_input_tokens=None, execution_latency_ms=0, warnings=(), diagnostics=ExecutionDiagnostics(strategy=Strategy.SEMANTIC_COMPRESSION, code=ExecutionCode.COMPLETED))
    evaluation = ExplicitTestEvaluator().evaluate(request, request, Strategy.SEMANTIC_COMPRESSION)
    gate = FallbackController().handle_execution(result, context.features, context.pricing, context.capabilities, context.policy, destination_route_allowed=True, evaluation=evaluation)
    assert not gate.use_optimized and gate.fallback_action.value == 'RAW_FORWARD'
