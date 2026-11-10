"""Importable isolated fixtures; synthetic TEST DATA only."""
from copy import deepcopy
from dataclasses import replace
from decimal import Decimal
import json
import time
from siriusx_optimizer import *
from siriusx_optimizer.evaluation import SemanticCheck, SemanticSummary
from siriusx_optimizer.tokenization import TokenCount
from siriusx_optimizer.strategies import *
from siriusx_optimizer.strategies.base import *
from siriusx_optimizer.gateway.security import SecurityPolicy
from siriusx_optimizer.strategy_estimator import StrategyProjection, estimate_strategy

def profitable_candidate(features, pricing, caps, policy, strategy=Strategy.DEDUPLICATE):
    return estimate_strategy(features, pricing, caps, policy, StrategyProjection(strategy=strategy, input_tokens=max(1, features.original_input_tokens // 4), output_tokens=features.estimated_output_tokens, quality_failure_probability=0, quality_confidence=1))

def dedup_candidates(features, pricing, capabilities, policy):
    assert not hasattr(features, 'messages') and (not hasattr(features, 'authorization'))
    return (estimate_strategy(features, pricing, capabilities, policy, StrategyProjection(strategy=Strategy.DEDUPLICATE, input_tokens=features.original_input_tokens // 2, output_tokens=features.estimated_output_tokens, quality_failure_probability=0, quality_confidence=1)),)

def route_candidates(features, pricing, capabilities, policy):
    return (estimate_strategy(features, pricing, capabilities, policy, StrategyProjection(strategy=Strategy.MODEL_ROUTE, input_tokens=features.original_input_tokens, output_tokens=features.estimated_output_tokens, quality_failure_probability=0, quality_confidence=1, destination_route_allowed=True), target_pricing=replace(pricing, model='CHEAPER', input_cost_per_million=0.1, output_cost_per_million=0.1), target_capabilities=replace(capabilities, model='CHEAPER')),)

class Fixture_test_gateway_ApprovedEvaluator_28:
    """Explicit local test mock; not a production semantic-quality claim."""

    def evaluate(self, original, optimized, strategy):
        assert 'authorization' not in original
        return evaluate_representation('identical test fixture', 'identical test fixture')

class Fixture_test_gateway_Evaluator_122:

    def __init__(self, *, _fixture_mode):
        self._fixture_mode = _fixture_mode

    def evaluate(self, before, after, strategy):
        if self._fixture_mode == 'evaluator_crash':
            raise RuntimeError('SECRET_EVALUATOR_EXCEPTION')
        if self._fixture_mode == 'bad_evaluator_result':
            return {'summary': 'SECRET_OUTPUT'}
        return evaluate_representation('50', '500') if self._fixture_mode == 'quality_fail' else evaluate_representation('original', 'changed')

class Fixture_test_gateway_Broken_131(DeduplicateStrategy):

    def execute(self, request, context):
        raise RuntimeError('SECRET_EXECUTOR_EXCEPTION')

class Fixture_test_known_blockers_ExplicitTestEvaluator_36:
    """Evaluate actual natural-language content; protocol/economic guards are separate.

    This synthetic semantic mock recognizes repeated words as the same meaning;
    it is not a production quality model and does not certify a tool-call graph.
    """

    def evaluate(self, original, optimized, strategy):

        def representation(request):
            texts = [message['content'] for message in request['messages'] if type(message['content']) is str]
            texts.extend((document['content'] for document in request.get('retrieved_documents', [])))
            return '\n'.join(texts)

        class RepeatedWords:

            def evaluate(self, before, after):
                same = set(before.split()) == set(after.split())
                return SemanticCheck(status=QualityStatus.PASS if same else QualityStatus.FAIL, confidence=1, summary=SemanticSummary.VERIFIED if same else SemanticSummary.MISMATCH)
        return evaluate_representation(representation(original), representation(optimized), semantic_evaluator=RepeatedWords())

class Fixture_test_known_blockers_NativeAdapter_56:

    def supports(self, capabilities):
        return True

    def compact(self, request, capabilities):
        request['messages'].pop(2)
        return request

class Fixture_test_known_blockers_ExpandingCompressor_81:

    def compress(self, chunks):
        return tuple((text * 3 for text in chunks))

class Fixture_conftest_MockNative_10:
    calls = 0

    def supports(self, capabilities):
        return True

    def compact(self, request, capabilities):
        self.calls += 1
        request['retrieved_documents'] = request['retrieved_documents'][:-1]
        return request

class Fixture_conftest_MockCompressor_20:
    calls = 0

    def compress(self, chunks):
        self.calls += 1
        return tuple(('Acme Corporation deployment process.' for text in chunks))

class Fixture_test_chunks_and_cache_NeverCall_100:

    def supports(self, capabilities):
        pytest.fail('Reusable prefix must not be changed')

    def field_order(self, request):
        pytest.fail('Reusable prefix must not be changed')

class Fixture_test_chunks_and_cache_Adapter_111:

    def supports(self, capabilities):
        return True

    def field_order(self, request):
        return tuple(reversed(request))

class Fixture_test_chunks_and_cache_Adapter_127:

    def __init__(self, *, _fixture_case):
        self._fixture_case = _fixture_case

    def supports(self, capabilities):
        return self._fixture_case != 'unsupported'

    def field_order(self, request):
        if self._fixture_case == 'missing_key':
            return tuple(request)[:-1]
        if self._fixture_case == 'mutate_message':
            request['messages'].reverse()
        elif self._fixture_case == 'mutate_tools':
            request['tools'] = [{'schema': 'corrupted'}]
        elif self._fixture_case == 'mutate_prefix':
            request['messages'][0]['content'] = 'Changed system instruction'
        return tuple(request)

class Fixture_test_controller_and_privacy_Broken_22:

    def __init__(self, *, _fixture_secret):
        self._fixture_secret = _fixture_secret

    def compress(self, chunks):
        raise RuntimeError(self._fixture_secret)

class Fixture_test_controller_and_privacy_BrokenCounter_27:

    def __init__(self, *, _fixture_secret):
        self._fixture_secret = _fixture_secret

    def count_request(self, request, capabilities):
        raise RuntimeError(self._fixture_secret)

class Fixture_test_controller_and_privacy_Broken_42:

    def compress(self, chunks):
        raise RuntimeError('SYNTHETIC')

class Fixture_test_controller_and_privacy_Broken_56:

    def compress(self, chunks):
        raise RuntimeError('SYNTHETIC')

class Fixture_test_controller_and_privacy_Bad_75:

    def compress(self, chunks):
        return ('Acme budget is 500.',)

class Fixture_test_execution_contract_Exact_121:

    def count_request(self, request, capabilities):
        return TokenCount(estimated_token_count=987, tokenizer_confidence=1, exact=True)

class Fixture_test_execution_contract_BadCounter_133:

    def __init__(self, *, _fixture_counter_result):
        self._fixture_counter_result = _fixture_counter_result

    def count_request(self, request, capabilities):
        return self._fixture_counter_result

class Fixture_test_execution_contract_Huge_164:

    def count_request(self, request, capabilities):
        return TokenCount(estimated_token_count=100000, tokenizer_confidence=1, exact=True)

class Fixture_test_hooks_and_routing_Hook_34:

    def __init__(self, *, _fixture_case):
        self._fixture_case = _fixture_case

    def supports(self, capabilities):
        return True

    def compact(self, request, capabilities):
        if self._fixture_case == 'prefix':
            request['messages'][0]['content'] = 'SECRET_CHANGED_PREFIX'
        elif self._fixture_case == 'current_user':
            request['messages'][-1]['content'] = 'Changed question'
        elif self._fixture_case == 'tools':
            request['tools'] = []
        elif self._fixture_case == 'examples':
            request['few_shot_examples'] = []
        elif self._fixture_case == 'model':
            request['model'] = 'OTHER'
        elif self._fixture_case == 'protected_document':
            request['retrieved_documents'].pop()
        elif self._fixture_case == 'invalid_shape':
            return {'messages': 'SECRET_INVALID'}
        else:
            request['messages'].clear()
            raise RuntimeError('SECRET_PROVIDER_ERROR')
        return request

class Fixture_test_hooks_and_routing_Local_76:

    def __init__(self, *, _fixture_request):
        self._fixture_request = _fixture_request

    def compress(self, chunks):
        assert type(chunks) is tuple and chunks == (self._fixture_request['retrieved_documents'][0]['content'],)
        return ('Acme Corporation deployment process.',)

class Fixture_test_hooks_and_routing_NeverCall_97:

    def compress(self, chunks):
        pytest.fail('Protected data must not reach compressor')

class Fixture_test_hooks_and_routing_Bad_107:

    def __init__(self, *, _fixture_output):
        self._fixture_output = _fixture_output

    def compress(self, chunks):
        return self._fixture_output

class Fixture_test_hooks_and_routing_Inflated_190:

    def count_request(self, request, capabilities):
        return TokenCount(estimated_token_count=90000, tokenizer_confidence=1, exact=True)
from siriusx_optimizer.post_execution import ExecutionObservation
from siriusx_optimizer.strategies.semantic_compression import CompressorOutput
from siriusx_optimizer.gateway.security import GatewayError, GatewayCode, SecurityDecision
from legacy_fixtures import Fixture_test_known_blockers_ExplicitTestEvaluator_36 as ExplicitTestEvaluator
AUDIT_SECRET = 'AUDIT_CUSTOMER_秘密_गुप्त_🔐'

def Fixture_test_prefix_and_shapes_dedup_12(f, p, c, policy):
    return (profitable_candidate(f, p, c, policy),)

class Fixture_test_prefix_and_shapes_SemanticApproval_20:

    def evaluate(self, *args):
        return evaluate_representation('test', 'test')

class Fixture_test_prefix_and_shapes_Adapter_32:

    def supports(self, caps):
        pytest.fail('Exact prefix must bypass adapter')

    def field_order(self, request):
        pytest.fail('Exact prefix must not be reordered')

def Fixture_test_prefix_and_shapes_candidates_35(f, p, c, policy):
    return (estimate_strategy(f, p, c, policy, StrategyProjection(strategy=Strategy.CACHE_ALIGN, input_tokens=f.original_input_tokens, output_tokens=f.estimated_output_tokens, cacheable_input_tokens=f.stable_prefix_tokens, cache_hit_probability=1, quality_failure_probability=0, quality_confidence=1)),)

class Fixture_test_prefix_and_shapes_Adapter_48:

    def __init__(self, *, _fixture_mutation):
        self._fixture_mutation = _fixture_mutation

    def supports(self, caps):
        return True

    def compact(self, request, caps):
        if self._fixture_mutation == 'system':
            request['messages'][0]['content'] = 'New system prompt'
        if self._fixture_mutation == 'current_user':
            request['messages'][-1]['content'] = 'Altered active objective'
        if self._fixture_mutation == 'tools':
            request['tools'] = []
        return request

def Fixture_test_prefix_and_shapes_candidates_56(f, p, c, policy):
    return (profitable_candidate(f, p, c, policy, Strategy.NATIVE_COMPACTION),)

class Fixture_test_remediation_economics_Compressor_87:

    def compress(self, chunks):
        return CompressorOutput(chunks=('Safe source evidence.',), observation=ExecutionObservation(compressor_cost_usd=1))

class Fixture_test_remediation_economics_Compressor_100:

    def __init__(self, *, _fixture_mode):
        self._fixture_mode = _fixture_mode

    def compress(self, chunks):
        if self._fixture_mode == 'expand':
            return tuple((text * 3 for text in chunks))
        return CompressorOutput(chunks=tuple(('Source context supporting the active objective.' for text in chunks)), observation=ExecutionObservation(compressor_cost_usd=1 if self._fixture_mode == 'measured_cost' else 0))

class Fixture_test_remediation_economics_Evaluator_105(ExplicitTestEvaluator):
    calls = 0

    def evaluate(self, *args):
        self.calls += 1
        return super().evaluate(*args)

class Fixture_test_remediation_economics_Miscounted_122(SemanticCompressionStrategy):

    def execute(self, request, context):
        request['retrieved_documents'][0]['content'] *= 3
        return StrategyExecutionResult(success=True, transformed_request=request, actual_input_tokens=0, execution_latency_ms=0, warnings=(), diagnostics=ExecutionDiagnostics(strategy=self.strategy, code=ExecutionCode.COMPLETED, estimated_input_tokens=0, tokenizer_confidence=1, tokenizer_exact=True))

class Fixture_test_fallback_Broken_33:

    def evaluate(self, original, optimized):
        raise RuntimeError('PRIVATE_FAILURE')

class Fixture_test_fallback_Plugin_65:

    def __init__(self, *, _fixture_confidence, _fixture_status, _fixture_summary):
        self._fixture_summary = _fixture_summary
        self._fixture_status = _fixture_status
        self._fixture_confidence = _fixture_confidence

    def evaluate(self, original, optimized):
        return SemanticCheck(status=self._fixture_status, confidence=self._fixture_confidence, summary=self._fixture_summary)

def Fixture_test_analyzer_local_count_162(text):
    assert 'SECRET_IMAGE' not in text and 'SECRET_SIGNED_URL' not in text
    return len(text)

class Fixture_test_analyzer_BadCounter_301:

    def count(self, text):
        return len(text)

class Fixture_test_security_Guard_45:
    allowed = True

    def preflight(self):
        return SecurityDecision(privacy_status=PrivacyStatus.ALLOWED if self.allowed else PrivacyStatus.BLOCKED, route_allowed=True)

    def authorize(self, provider, model):
        return self.preflight()

    def permits_credential_route(self, original, destination):
        return True

def Fixture_test_security_stop_72(*args):
    raise GatewayError(GatewayCode.PRIVACY_POLICY_BLOCKED, 403)

class Fixture_test_security_BrokenGuard_137:

    def preflight(self):
        raise RuntimeError('SECRET_POLICY_FAILURE')
