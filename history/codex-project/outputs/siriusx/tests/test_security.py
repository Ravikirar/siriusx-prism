from dataclasses import replace
import json
import logging
import pytest
from fastapi.testclient import TestClient
from siriusx_optimizer import PrivacyStatus, Strategy
from siriusx_optimizer.gateway.providers import ProviderRoute
from siriusx_optimizer.gateway.security import GatewayCode, GatewayError, SecurityDecision, SecurityPolicy, checked_security, parse_payload, request_headers
from test_gateway import AUTH, HEADERS, gateway_factory, payload, dedup_candidates, route_candidates

@pytest.mark.parametrize('privacy', [PrivacyStatus.BLOCKED, PrivacyStatus.UNKNOWN])
@pytest.mark.parametrize('bypass', ['true', 'false'])
def test_privacy_stop_before_optimizer_and_upstream(privacy, bypass, gateway_factory):

    def forbidden(*args):
        pytest.fail('Privacy stop must precede optimizer')
    security = SecurityPolicy(privacy_status=privacy, allowed_routes=frozenset({('TEST', 'MODEL')}))
    app, _, observed = gateway_factory(security=security, candidates=forbidden)
    with TestClient(app) as client:
        response = client.post('/v1/chat/completions', content=b'malformed SECRET', headers=HEADERS | {'X-SiriusX-Bypass': bypass})
    assert response.status_code == 403 and (not observed)
    assert response.json()['error']['code'] == 'PRIVACY_POLICY_BLOCKED'

def test_forbidden_original_route_stops_even_with_bypass(gateway_factory):
    security = SecurityPolicy(privacy_status=PrivacyStatus.ALLOWED)
    app, _, observed = gateway_factory(security=security)
    with TestClient(app) as client:
        response = client.post('/v1/chat/completions', headers=HEADERS | {'X-SiriusX-Bypass': 'true'}, json=payload())
    assert response.status_code == 403 and (not observed)

def test_forbidden_destination_cannot_be_reclassified_as_optimizer_error(gateway_factory):
    security = SecurityPolicy(privacy_status=PrivacyStatus.ALLOWED, allowed_routes=frozenset({('TEST', 'MODEL')}))
    app, _, observed = gateway_factory(security=security, candidates=route_candidates)
    with TestClient(app) as client:
        response = client.post('/v1/chat/completions', headers=HEADERS, json=payload())
    assert response.status_code == 403 and (not observed)
    assert response.json()['error']['code'] == 'PROVIDER_ROUTE_FORBIDDEN'

@pytest.mark.parametrize('stage', ['optimizer', 'evaluator'])
def test_privacy_revocation_prevents_raw_fallback_after_crash(stage, gateway_factory):
    from policy_fixture_control import FaultPolicy, WorkerObservation
    from callback_fixtures import FaultEvaluator
    guard = FaultPolicy('privacy', 'TEST', 'MODEL')
    app, pipeline, observed = gateway_factory(security=guard.policy, candidates='callback_fixtures:crashing_candidates' if stage == 'optimizer' else dedup_candidates, evaluator=FaultEvaluator('evaluator_crash'))
    guard.bind(pipeline)
    observer = WorkerObservation(pipeline.callback_supervisor, target=1 if stage == 'optimizer' else 2, started=True, action=lambda: setattr(guard, 'revoked', True))
    request = payload(retrieved_documents=[{'content': 'Evidence ' * 100}, {'content': 'Evidence ' * 100}])
    with TestClient(app) as client:
        response = client.post('/v1/chat/completions', headers=HEADERS, json=request)
    assert response.status_code == 403 and (not observed) and ('SECRET' not in response.text)
    observer.close()

@pytest.mark.parametrize('stage', ['optimizer', 'executor', 'evaluator'])
def test_explicit_privacy_exception_never_triggers_generic_raw_fallback(gateway_factory, stage):
    from legacy_fixtures import Fixture_test_security_stop_72 as stop
    from siriusx_optimizer.strategies import DeduplicateStrategy
    from callback_fixtures import PrivacyExceptionExecutor as Executor
    from callback_fixtures import PrivacyExceptionEvaluator as Evaluator
    app, _, observed = gateway_factory(candidates=stop if stage == 'optimizer' else dedup_candidates, executors=(Executor(),) if stage == 'executor' else None, evaluator=Evaluator() if stage == 'evaluator' else None)
    with TestClient(app) as client:
        response = client.post('/v1/chat/completions', headers=HEADERS, json=payload(retrieved_documents=[{'content': 'Evidence ' * 50}, {'content': 'Evidence ' * 50}]))
    assert response.status_code == 403 and (not observed)

@pytest.mark.parametrize('headers,status', [({}, 401), ({'authorization': 'SECRET_INVALID'}, 400), ({'authorization': AUTH, 'X-SiriusX-Bypass': 'SECRET_INVALID'}, 400)])
def test_auth_and_bypass_errors_never_echo_inputs(headers, status, gateway_factory):
    app, _, observed = gateway_factory()
    with TestClient(app) as client:
        response = client.post('/v1/chat/completions', headers=headers, json=payload())
    assert response.status_code == status and (not observed)
    assert 'SECRET' not in response.text and AUTH not in response.text

@pytest.mark.parametrize('headers', [[(b'authorization', b'Bearer SECRET'), (b'authorization', b'Bearer SECOND')], [(b'authorization', b'Bearer SECRET\r\nX: injected')], [(b'authorization', b'Bearer ' + b'SECRET' * 2000)], [(b'authorization', b'Bearer SECRET'), (b'x-siriusx-bypass', b'true'), (b'x-siriusx-bypass', b'false')]])
def test_ambiguous_or_injected_headers_rejected_without_error_echo(headers):
    with pytest.raises(GatewayError) as error:
        request_headers(headers)
    assert 'SECRET' not in str(error.value) and error.value.__context__ is None

@pytest.mark.parametrize('endpoint', ['https://user:SECRET@example.com/v1', 'https://example.com/v1?api_key=SECRET', 'https://example.com/v1#SECRET', 'http://remote.example/v1', 'file:///SECRET', 'https://example.com:SECRET/v1'])
def test_credentials_and_user_urls_cannot_select_provider_endpoint(endpoint):
    with pytest.raises(ValueError) as error:
        ProviderRoute(provider='TEST', model='MODEL', endpoint=endpoint)
    assert 'SECRET' not in str(error.value)

def test_local_http_requires_explicit_development_permission():
    assert ProviderRoute(provider='TEST', model='MODEL', endpoint='http://127.0.0.1:8001/v1', allow_local_http=True)
    with pytest.raises(ValueError):
        ProviderRoute(provider='TEST', model='MODEL', endpoint='http://remote.example/v1', allow_local_http=True)

def test_authorization_and_customer_bodies_never_enter_logs_or_errors(gateway_factory, caplog, capsys):
    secret = 'CUSTOMER_SECRET_गुप्त_🔐'
    app, pipeline, observed = gateway_factory()
    with caplog.at_level(logging.DEBUG):
        with TestClient(app) as client:
            good = client.post('/v1/chat/completions', headers=HEADERS, json=payload(messages=[{'role': 'user', 'content': secret}]))
            bad = client.post('/v1/chat/completions', headers=HEADERS, content=json.dumps({'model': 'MODEL', 'messages': secret}).encode())
    assert good.status_code == 200 and bad.status_code == 400
    exported = caplog.text + str(capsys.readouterr()) + bad.text + repr(pipeline.__dict__)
    assert secret not in exported and json.dumps(secret)[1:-1] not in exported and (AUTH not in exported)
    assert all(('authorization' not in item['request'].headers for item in observed))
    assert logging.getLogger('httpcore.http11').disabled

def test_policy_service_failure_is_stop_not_raw(gateway_factory):
    from legacy_fixtures import Fixture_test_security_BrokenGuard_137 as BrokenGuard
    app, _, observed = gateway_factory(security=BrokenGuard())
    with TestClient(app) as client:
        response = client.post('/v1/chat/completions', headers=HEADERS, json=payload())
    assert response.status_code == 403 and (not observed) and ('SECRET' not in response.text)

def test_cross_provider_auth_forwarding_is_separately_opt_in(gateway_factory):
    from siriusx_optimizer.strategy_estimator import StrategyProjection, estimate_strategy
    from callback_fixtures import other_provider_route as source
    app, _, observed = gateway_factory(candidates=source)
    with TestClient(app) as client:
        response = client.post('/v1/chat/completions', headers=HEADERS, json=payload())
    assert response.status_code == 403 and (not observed)

def test_custom_exception_and_malformed_unicode_have_fixed_errors():
    for raw in (b'{"model":"MODEL","messages":"SECRET"}', '秘密 {broken'.encode()):
        with pytest.raises(GatewayError) as error:
            parse_payload(raw)
        assert 'SECRET' not in str(error.value) and '秘密' not in str(error.value)
        assert error.value.__context__ is None
