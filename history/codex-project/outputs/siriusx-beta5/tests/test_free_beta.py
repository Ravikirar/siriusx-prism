"""Focused offline Stage 11 access, limit, privacy and rollback checks."""
import json
from decimal import Decimal
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from siriusx_beta2.errors import BetaError, Code
from siriusx_beta2_stage7 import prism_gemini38_profile as profile
from siriusx_beta4.ops import reconcile
from siriusx_beta5.app import create_app
from siriusx_beta5.ledger import REQUESTS_PER_USER_PER_DAY
from siriusx_beta5.service import FreeBetaService

BODY = {'model': 'gemini-3.8-flash', 'messages': [{'role': 'user',
        'content': 'Private sample. Keep this sample out of metadata.'}],
        'max_completion_tokens': 32, 'stream': False}
SECRET = 'synthetic-provider-key-never-persist'
ADMIN = 'Z' * 48


class Provider:
    def __init__(self, fail=False):
        self.fail = fail
        self.counted = 0
        self.generated = 0

    async def close(self):
        pass

    async def count(self, body, _key):
        self.counted += 1
        if self.fail:
            raise BetaError(Code.UPSTREAM, 502, provider_status=503)
        return max(1, len(json.dumps(body).encode()) // 4)

    async def generate(self, body, _key, _stream):
        self.generated += 1
        count = max(1, len(json.dumps(body).encode()) // 4)
        return ('safe answer', {'promptTokenCount': count, 'cachedContentTokenCount': None,
            'candidatesTokenCount': 2, 'thoughtsTokenCount': None,
            'totalTokenCount': count + 2}, 'gemini-3.8-flash', None, 4.0)


class NoWorker:
    def ready(self):
        return False

    def close(self):
        pass


def configured(tmp_path, *, clients=3, provider=None):
    identities = tuple(str(uuid4()) for _ in range(clients))
    provider = provider or Provider()
    service = FreeBetaService(tmp_path, client_ids=identities, admin_token=ADMIN,
        provider=provider, supervisor=NoWorker(), provider_key=SECRET)
    tokens = tuple(chr(65 + index) * 48 for index in range(clients))
    for client, token in zip(identities, tokens):
        service.auth.enroll(client, token, ['SYN-02'])
    headers = tuple({'Authorization': f'Bearer {client}.{token}'}
                    for client, token in zip(identities, tokens))
    return service, provider, identities, headers


def test_defaults_free_cohort_and_no_public_signup(tmp_path):
    service, _provider, clients, _headers = configured(tmp_path)
    flags = service.controls.read()
    assert flags['optimization_enabled'] and flags['privacy_allowed'] and flags['route_allowed']
    assert not flags['live_approved']
    with TestClient(create_app(service)) as app:
        routes = {route.path for route in app.app.routes}
        assert not any('signup' in route or 'billing' in route or 'invoice' in route for route in routes)
        assert app.get('/health/ready').json()['billing'] == 'FREE_TESTING'
    with pytest.raises(ValueError, match='BETA5_COHORT_LIMIT'):
        FreeBetaService(tmp_path / 'too-many', client_ids=(*clients, str(uuid4()),
            str(uuid4()), str(uuid4())), provider=Provider(), supervisor=NoWorker())


def test_tenant_metadata_and_admin_permissions(tmp_path):
    service, provider, clients, headers = configured(tmp_path)
    service.controls.set(live_approved=True)
    with TestClient(create_app(service)) as app:
        for header in headers[:2]:
            response = app.post('/v1/chat/completions', headers=header, json=BODY)
            assert response.status_code == 200
            assert response.json()['strategy'] == 'NO_OP'
            assert response.json()['optimization_message'].startswith('Request sent normally')
        a = app.get('/beta/metadata', headers=headers[0]).json()
        b = app.get('/beta/metadata', headers=headers[1]).json()
        assert app.get('/beta/admin/metadata').status_code == 401
        assert app.get('/beta/admin/metadata', headers=headers[0]).status_code == 401
        admin = app.get('/beta/admin/metadata', headers={'Authorization': f'Bearer {ADMIN}'})
        assert admin.status_code == 200
        metrics = admin.json()['metrics']
        assert metrics['active_beta_users'] == 3 and metrics['requests'] == 2
        assert metrics['no_op'] == 2 and metrics['optimized'] == 0
        assert metrics['provider_spend_estimated_usd'] != '0'
        assert {user['client_id'] for user in metrics['users']} == set(clients)
        assert app.get('/beta/admin').status_code == 200
        assert app.get('/').status_code == 200
    assert provider.generated == 2
    assert a['requests'] == b['requests'] == 1
    assert set(a['records'][0]) == {'timestamp_bucket', 'strategy', 'tokens_before',
        'tokens_after', 'tokens_saved', 'estimated_provider_saving_usd',
        'optimization_latency_ms'}
    assert clients[0] not in json.dumps(b) and clients[1] not in json.dumps(a)
    retained = ''.join(path.read_text(encoding='utf-8') for path in (
        service.journal.path, service.billing_journal.path, service.ops_journal.path))
    assert BODY['messages'][0]['content'] not in retained and SECRET not in retained
    assert ADMIN not in retained and 'Bearer ' not in retained


def test_user_daily_count_and_spend_are_separate_with_shared_cap(tmp_path):
    service, _provider, clients, _headers = configured(tmp_path)
    endpoint = profile.BASE + ':generateContent'
    for _ in range(6):
        request = str(uuid4())
        with service.ledger.bind(clients[0]):
            service.ledger.admit(request)
            service.ledger.reserve_native(request, endpoint, 3300)
    refused = str(uuid4())
    with service.ledger.bind(clients[0]):
        service.ledger.admit(refused)
        with pytest.raises(BetaError) as raised:
            service.ledger.reserve_native(refused, endpoint, 3300)
    assert raised.value.code is Code.SPEND_LIMIT
    with service.ledger.bind(clients[1]):
        request = str(uuid4())
        service.ledger.admit(request)
        service.ledger.reserve_native(request, endpoint, 3300)
    first = service.ledger.tenant_snapshot(clients[0])
    second = service.ledger.tenant_snapshot(clients[1])
    assert Decimal(first['reserved_today_usd']) > Decimal(second['reserved_today_usd'])
    assert second['requests_today'] == 1
    assert Decimal(service.ledger.snapshot()['lifetime_reserved_usd']) <= Decimal(1)
    for _ in range(REQUESTS_PER_USER_PER_DAY - first['requests_today']):
        with service.ledger.bind(clients[0]):
            service.ledger.admit(str(uuid4()))
    with service.ledger.bind(clients[0]), pytest.raises(BetaError) as raised:
        service.ledger.admit(str(uuid4()))
    assert raised.value.code is Code.RATE_LIMIT


def test_privacy_stop_and_rollback_never_dispatch(tmp_path):
    service, provider, _clients, headers = configured(tmp_path)
    service.controls.set(live_approved=True, privacy_allowed=False)
    with TestClient(create_app(service)) as app:
        blocked = app.post('/v1/chat/completions', headers=headers[0], json=BODY)
        assert blocked.status_code == 403
        assert blocked.json()['error']['message'] == 'Request blocked by safety or routing policy.'
        assert provider.counted == provider.generated == 0
        service.controls.set(privacy_allowed=True, shutdown=True)
        assert app.post('/v1/chat/completions', headers=headers[0], json=BODY).status_code == 503
        assert provider.counted == provider.generated == 0
    assert service._provider_key is None and service._admin_token is None


def test_provider_failure_message_and_breaker_event(tmp_path):
    service, provider, _clients, headers = configured(tmp_path, provider=Provider(fail=True))
    service.controls.set(live_approved=True)
    with TestClient(create_app(service)) as app:
        statuses = [app.post('/v1/chat/completions', headers=headers[0], json=BODY)
                    for _ in range(3)]
    assert all(item.status_code == 502 and
        item.json()['error']['message'] == 'AI provider is temporarily unavailable.' for item in statuses)
    assert provider.counted == 3 and provider.generated == 0
    assert len(service.breaker_journal.records()) == 1
    assert service.breaker.open and service.controls.read()['shutdown']


def test_invoice_pipeline_requires_actual_provider_export_for_billing(tmp_path):
    service, _provider, _clients, headers = configured(tmp_path)
    service.controls.set(live_approved=True)
    with TestClient(create_app(service)) as app:
        assert app.post('/v1/chat/completions', headers=headers[0], json=BODY).status_code == 200
    billing = service.billing_journal.records()
    events = service.ops_journal.records()
    day = billing[0]['timestamp_bucket'][:10]
    invoice = {'provider': 'GEMINI', 'model': 'gemini-3.8-flash',
        'day': day, 'currency': 'USD', 'billed_usd': billing[0]['estimated_provider_cost_usd']}
    assert reconcile(billing, events, invoice)['status'] == 'MATCH'
    assert reconcile(billing, events, {**invoice, 'billed_usd': '99'})['status'] == 'VARIANCE'
    assert not any('charge' in path or 'invoice' in path for path in
                   ('/v1/chat/completions', '/beta/metadata', '/beta/admin/metadata'))
