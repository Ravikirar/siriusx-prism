"""Fault injection before planning, after execution, and immediately before fallback."""
import json
import logging
from dataclasses import replace
import httpx
import pytest
from fastapi.testclient import TestClient
from siriusx_optimizer import PrivacyStatus, Strategy, evaluate_representation
from siriusx_optimizer.gateway.security import SecurityDecision, SecurityPolicy
from siriusx_optimizer.strategies import DeduplicateStrategy
from siriusx_optimizer.strategy_estimator import estimate_strategy, StrategyProjection
from .conftest import AUDIT_AUTH, AUDIT_SECRET, profitable_candidate

def source(features, pricing, caps, policy):
    return (profitable_candidate(features, pricing, caps, policy),)

@pytest.mark.parametrize('privacy', [PrivacyStatus.BLOCKED, PrivacyStatus.UNKNOWN])
@pytest.mark.parametrize('bypass', [False, True])
def test_privacy_denial_preempts_content_bypass_and_optimizer_fault(adversarial_gateway, audit_payload, privacy, bypass):

    def crash(*args):
        pytest.fail('Denied request entered optimizer')
    security = SecurityPolicy(privacy_status=privacy, allowed_routes=frozenset({('AUDIT', 'MODEL')}))
    app, _, sent = adversarial_gateway(security=security, candidates=crash)
    with TestClient(app) as client:
        response = client.post('/v1/chat/completions', headers={'authorization': AUDIT_AUTH, 'X-SiriusX-Bypass': str(bypass).lower()}, json=audit_payload)
    assert response.status_code == 403 and (not sent)
    assert AUDIT_AUTH not in response.text and AUDIT_SECRET not in response.text

@pytest.mark.parametrize('fault', ['optimizer_crash', 'executor_crash', 'evaluator_crash', 'quality_fail', 'quality_unknown'])
@pytest.mark.parametrize('revocation', ['none', 'privacy', 'route'])
def test_faults_cannot_forward_optimized_or_bypass_current_permission(adversarial_gateway, audit_payload, fault, revocation):
    from policy_fixture_control import FaultPolicy, WorkerObservation
    from callback_fixtures import FaultExecutor, FaultEvaluator
    guard = FaultPolicy(revocation)
    app, pipeline, sent = adversarial_gateway(security=guard.policy, candidates='callback_fixtures:crashing_candidates' if fault == 'optimizer_crash' else 'callback_fixtures:dedup_candidates', evaluator=FaultEvaluator(fault), executors=(FaultExecutor(),) if fault == 'executor_crash' else None)
    guard.bind(pipeline)
    observer = WorkerObservation(pipeline.callback_supervisor, target=1 if fault == 'optimizer_crash' else 2, started=True, action=lambda: setattr(guard, 'revoked', True))
    raw = json.dumps(audit_payload, ensure_ascii=False, indent=2).encode()
    with TestClient(app) as client:
        response = client.post('/v1/chat/completions', headers={'authorization': AUDIT_AUTH}, content=raw)
    if revocation == 'none':
        assert response.status_code == 200 and len(sent) == 1 and (sent[0].content == raw)
    else:
        assert response.status_code == 403 and (not sent)
    assert AUDIT_SECRET not in response.text
    observer.close()

def test_forbidden_destination_is_stop_even_if_original_route_allowed(adversarial_gateway, audit_payload):
    from callback_fixtures import audit_route as route
    audit_payload['optimization']['allow_model_routing'] = True
    app, _, sent = adversarial_gateway(candidates=route, security=SecurityPolicy(privacy_status=PrivacyStatus.ALLOWED, allowed_routes=frozenset({('AUDIT', 'MODEL')})))
    with TestClient(app) as client:
        response = client.post('/v1/chat/completions', headers={'authorization': AUDIT_AUTH}, json=audit_payload)
    assert response.status_code == 403 and (not sent)

@pytest.mark.parametrize('fault', ['preflight', 'prepare', 'dispatch'])
def test_unhandled_app_errors_fail_closed_without_replay(adversarial_gateway, audit_payload, monkeypatch, fault):
    app, pipeline, sent = adversarial_gateway()

    def crash(*args, **kwargs):
        raise RuntimeError(AUDIT_SECRET + AUDIT_AUTH)
    monkeypatch.setattr(pipeline, {'preflight': 'preflight', 'prepare': 'prepare', 'dispatch': 'authorize_dispatch'}[fault], crash)
    with TestClient(app) as client:
        response = client.post('/v1/chat/completions', headers={'authorization': AUDIT_AUTH}, json=audit_payload)
    assert response.status_code == 500 and (not sent) and (AUDIT_SECRET not in response.text) and (AUDIT_AUTH not in response.text)

@pytest.mark.parametrize('upstream_status', [200, 401, 500])
def test_credentials_never_enter_logs_errors_or_survive_outbound_cleanup(adversarial_gateway, audit_payload, caplog, upstream_status):

    async def async_provider_fixture_1(req):
        return httpx.Response(upstream_status, headers={'authorization': AUDIT_AUTH, 'set-cookie': 'api_key=AUDIT_FAKE'}, json={'ok': True})
    app, _, sent = adversarial_gateway(handler=async_provider_fixture_1)
    with caplog.at_level(logging.DEBUG), TestClient(app) as client:
        response = client.post('/v1/chat/completions', headers={'authorization': AUDIT_AUTH}, json=audit_payload)
    assert len(sent) == 1 and 'authorization' not in sent[0].headers
    assert AUDIT_AUTH not in caplog.text + response.text + str(dict(response.headers))
    assert AUDIT_SECRET not in caplog.text + response.text

@pytest.mark.parametrize('headers', [[('authorization', AUDIT_AUTH), ('authorization', AUDIT_AUTH)], [('authorization', AUDIT_AUTH), ('x-siriusx-bypass', 'true'), ('x-siriusx-bypass', 'false')], [('authorization', 'Bearer ' + 'A' * 8200)]])
def test_duplicate_or_oversized_headers_never_dispatch(adversarial_gateway, headers):
    app, _, sent = adversarial_gateway()
    with TestClient(app) as client:
        response = client.post('/v1/chat/completions', headers=headers, json={'model': 'MODEL', 'messages': []})
    assert response.status_code == 400 and (not sent)
