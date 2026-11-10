"""Stable content and schema preservation across real strategy transformations."""
from copy import deepcopy
import json
import pytest
from fastapi.testclient import TestClient
from siriusx_optimizer import Strategy, evaluate_representation
from siriusx_optimizer.strategies import CacheAlignStrategy, NativeCompactionStrategy
from siriusx_optimizer.strategy_estimator import StrategyProjection, estimate_strategy
from .conftest import AUDIT_AUTH, profitable_candidate
from legacy_fixtures import Fixture_test_prefix_and_shapes_dedup_12 as dedup

@pytest.mark.parametrize('suffix', ['English', 'हिन्दी', '中文', '🔐🚙', 'é'])
def test_exact_static_prefix_and_tool_schema_survive_safe_dedup(adversarial_gateway, audit_payload, suffix):
    audit_payload['messages'][0]['content'] = 'Never modify this stable prefix. ' + suffix
    audit_payload['tools'] = [{'type': 'function', 'function': {'name': 'lookup', 'parameters': {'type': 'object', 'properties': {'id': {'type': 'string'}}, 'required': ['id']}}}]
    before = deepcopy(audit_payload)
    from legacy_fixtures import Fixture_test_prefix_and_shapes_SemanticApproval_20 as SemanticApproval
    app, _, sent = adversarial_gateway(candidates=dedup, evaluator=SemanticApproval())
    with TestClient(app) as client:
        result = client.post('/v1/chat/completions', headers={'authorization': AUDIT_AUTH}, json=audit_payload)
    assert result.status_code == 200
    forwarded = json.loads(sent[0].content)
    assert forwarded['messages'] == before['messages'] and forwarded['tools'] == before['tools']
    assert len(forwarded['retrieved_documents']) == 1

def test_cache_alignment_never_calls_adapter_to_reorder_an_exact_reusable_prefix(adversarial_gateway, audit_payload):
    from legacy_fixtures import Fixture_test_prefix_and_shapes_Adapter_32 as Adapter
    from legacy_fixtures import Fixture_test_prefix_and_shapes_candidates_35 as candidates
    app, _, sent = adversarial_gateway(candidates=candidates, executors=(CacheAlignStrategy(Adapter()),))
    with TestClient(app) as client:
        response = client.post('/v1/chat/completions', headers={'authorization': AUDIT_AUTH}, json=audit_payload)
    assert response.status_code == 200 and json.loads(sent[0].content) == audit_payload

@pytest.mark.parametrize('mutation', ['system', 'tools', 'current_user'])
def test_native_adapter_mutations_of_protected_request_structure_fall_back_raw(adversarial_gateway, audit_payload, mutation):
    from legacy_fixtures import Fixture_test_prefix_and_shapes_Adapter_48 as Adapter
    audit_payload['tools'] = [{'type': 'function', 'function': {'name': 'lookup', 'parameters': {'type': 'object'}}}]
    from legacy_fixtures import Fixture_test_prefix_and_shapes_candidates_56 as candidates
    app, _, sent = adversarial_gateway(candidates=candidates, executors=(NativeCompactionStrategy(Adapter(_fixture_mutation=mutation)),))
    raw = json.dumps(audit_payload, ensure_ascii=False, indent=2).encode()
    with TestClient(app) as client:
        response = client.post('/v1/chat/completions', headers={'authorization': AUDIT_AUTH}, content=raw)
    assert response.status_code == 200 and sent[0].content == raw
