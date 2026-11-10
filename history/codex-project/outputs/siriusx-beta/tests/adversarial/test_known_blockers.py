"""Desired invariants for confirmed audit findings. Failures are intentional evidence.

No xfail/skip: these tests must turn green only after the actual defect is fixed.
"""
import json
from decimal import Decimal
import pytest
from fastapi.testclient import TestClient
from siriusx_optimizer import AnalysisContext, PrivacyStatus, QualityStatus, Strategy, analyze_request, evaluate_representation
from siriusx_optimizer.evaluation import SemanticCheck, SemanticSummary
from siriusx_optimizer.strategies import ChunkPermissions, SemanticCompressionStrategy, NativeCompactionStrategy
from .conftest import AUDIT_AUTH, profitable_candidate

@pytest.mark.parametrize('body', [b'{"model":"MODEL","messages":[],"temperature":1e9999}', b'{"model":"MODEL","messages":[],"vendor":{"rate":-1e9999}}'], ids=['temperature-overflow', 'nested-extension-overflow'])
def test_audit_c01_float_overflow_must_not_bypass_nonfinite_json_rejection(adversarial_gateway, body):
    app, _, sent = adversarial_gateway()
    with TestClient(app) as client:
        response = client.post('/v1/chat/completions', headers={'authorization': AUDIT_AUTH}, content=body)
    assert response.status_code == 400 and (not sent), 'C01: exponent overflow was forwarded as nonfinite decoded JSON'

@pytest.mark.parametrize('call', [None, 50, {'type': 'function', 'function': {'name': 'lookup', 'arguments': {}}}], ids=['null-call', 'scalar-call', 'nonstring-arguments'])
def test_audit_c02_malformed_tool_call_entries_must_be_rejected(adversarial_gateway, call):
    request = {'model': 'MODEL', 'messages': [{'role': 'assistant', 'content': None, 'tool_calls': [call]}]}
    app, _, sent = adversarial_gateway()
    with TestClient(app) as client:
        response = client.post('/v1/chat/completions', headers={'authorization': AUDIT_AUTH}, json=request)
    assert response.status_code == 400 and (not sent), 'C02: invalid tool-call entry reached upstream'
from legacy_fixtures import Fixture_test_known_blockers_ExplicitTestEvaluator_36 as ExplicitTestEvaluator

def test_audit_c03_native_compaction_cannot_leave_orphan_tool_response(adversarial_gateway):
    from legacy_fixtures import Fixture_test_known_blockers_NativeAdapter_56 as NativeAdapter

    def candidates(f, p, c, policy):
        return (profitable_candidate(f, p, c, policy, Strategy.NATIVE_COMPACTION),)
    request = {'model': 'MODEL', 'messages': [{'role': 'system', 'content': 'Invariant system instruction.'}, {'role': 'user', 'content': 'Look up evidence.'}, {'role': 'assistant', 'content': None, 'tool_calls': [{'id': 'call_lookup', 'type': 'function', 'function': {'name': 'lookup', 'arguments': '{}'}}]}, {'role': 'tool', 'tool_call_id': 'call_lookup', 'content': 'Verified source evidence.'}, {'role': 'user', 'content': 'Write the current report.'}], 'tools': [{'type': 'function', 'function': {'name': 'lookup', 'parameters': {'type': 'object', 'properties': {}}}}]}
    app, _, sent = adversarial_gateway(candidates=candidates, evaluator=ExplicitTestEvaluator(), executors=(NativeCompactionStrategy(NativeAdapter()),), permissions=ChunkPermissions())
    with TestClient(app) as client:
        response = client.post('/v1/chat/completions', headers={'authorization': AUDIT_AUTH}, json=request)
    assert response.status_code == 200
    forwarded = json.loads(sent[0].content)
    issued = {call['id'] for message in forwarded['messages'] for call in message.get('tool_calls', [])}
    referenced = {message['tool_call_id'] for message in forwarded['messages'] if message['role'] == 'tool'}
    assert referenced <= issued, 'C03: native compaction forwarded orphan tool result after quality PASS'

def test_audit_c04_expanded_compressor_output_must_not_be_dispatched_as_profitable(adversarial_gateway, audit_payload):
    from legacy_fixtures import Fixture_test_known_blockers_ExpandingCompressor_81 as ExpandingCompressor

    def candidates(f, p, c, policy):
        return (profitable_candidate(f, p, c, policy, Strategy.SEMANTIC_COMPRESSION),)
    app, pipeline, sent = adversarial_gateway(candidates=candidates, evaluator=ExplicitTestEvaluator(), executors=(SemanticCompressionStrategy(ExpandingCompressor()),), permissions=ChunkPermissions(compress_indices=frozenset({0})))
    caps = pipeline.providers.capabilities(pipeline.providers.original_route('MODEL'))
    context = AnalysisContext(privacy_status=PrivacyStatus.ALLOWED, original_route_allowed=True, estimated_output_tokens=20)
    before = analyze_request(audit_payload, capabilities=caps, policy=pipeline.policy, context=context)
    with TestClient(app) as client:
        response = client.post('/v1/chat/completions', headers={'authorization': AUDIT_AUTH}, json=audit_payload)
    assert response.status_code == 200 and len(sent) == 1
    after = analyze_request(json.loads(sent[0].content), capabilities=caps, policy=pipeline.policy, context=context)
    price = pipeline.providers.pricing(pipeline.providers.original_route('MODEL'))

    def bill(features):
        return (Decimal(features.original_input_tokens) * Decimal(str(price.input_cost_per_million)) + Decimal(features.estimated_output_tokens) * Decimal(str(price.output_cost_per_million))) / Decimal(1000000)
    assert bill(after) <= bill(before), 'C04: post-execution expected target cost exceeds baseline and was still dispatched'
