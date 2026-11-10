"""Offline closed-route and inherited-control checks. No provider network."""
import asyncio
import json
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient
from siriusx_beta2.errors import BetaError, Code
from siriusx_beta6.adapter import MODEL, outbound, validate
from siriusx_beta6.app import create_app
from siriusx_beta6.provider import InceptionProvider
from siriusx_beta6.service import InceptionOwnerService
from siriusx_beta6.telemetry import validate as validate_record

PROMPT = 'Owner asks about a normal feature. गोपनीय-TEST-ONLY'
SECRET = 'synthetic-secret-never-retain-003'
BODY = {'model': MODEL, 'messages': [{'role': 'system', 'content': 'Be concise.'},
        {'role': 'user', 'content': PROMPT}], 'temperature': 0.5,
        'max_completion_tokens': 32, 'stream': False}


class FakeProvider:
    def __init__(self, *, fail=False):
        self.fail = fail
        self.calls = 0
        self.body = None

    async def close(self):
        pass

    async def generate(self, body, _key):
        self.calls += 1
        self.body = body
        if self.fail:
            raise BetaError(Code.UPSTREAM, 502, provider_status=503)
        return ('Ordinary answer, no owner content persisted.',
            {'prompt_tokens': 19, 'completion_tokens': 7, 'total_tokens': 26},
            MODEL, 4.0)


class NoWorker:
    def ready(self):
        return False

    def close(self):
        pass


def setup(tmp_path, monkeypatch, *, fail=False, clients=1):
    from pathlib import Path
    root = Path(__file__).resolve().parents[3]
    monkeypatch.setenv('SIRIUSX_PARENT_LEDGER_PATH', str(root / 'outputs/STAGING_BUDGET_LEDGER.json'))
    identities = tuple(str(uuid4()) for _ in range(clients))
    provider = FakeProvider(fail=fail)
    service = InceptionOwnerService(tmp_path, client_ids=identities,
        provider=provider, provider_key=SECRET, supervisor=NoWorker())
    tokens = tuple(chr(65 + index) * 48 for index in range(clients))
    for client, token in zip(identities, tokens):
        service.auth.enroll(client, token, ['SYN-02'])
    headers = tuple({'Authorization': f'Bearer {client}.{token}'}
                    for client, token in zip(identities, tokens))
    return service, provider, headers[0] if clients == 1 else headers, identities[0]


def test_arbitrary_owner_request_model_and_noop_body_parity(tmp_path, monkeypatch):
    service, provider, headers, _client = setup(tmp_path, monkeypatch)
    service.controls.set(live_approved=True)
    with TestClient(create_app(service)) as app:
        response = app.post('/v1/chat/completions', headers=headers, json=BODY)
        assert response.status_code == 200
        assert response.json()['model'] == MODEL
        assert response.json()['strategy'] == 'NO_OP'
        assert app.get('/health/ready').json()['provider'] == 'INCEPTION'
        record = app.get('/beta/metadata', headers=headers).json()['records'][0]
        assert record['tokens_before'] == record['tokens_after'] == 19
    assert provider.calls == 1 and provider.body == outbound(BODY)
    assert service._provider_key is None
    with pytest.raises(BetaError) as error:
        validate({**BODY, 'model': 'gemini-3.8-flash'})
    assert error.value.code is Code.INVALID_REQUEST


@pytest.mark.parametrize('flag,code', [('privacy_allowed', Code.PRIVACY),
    ('route_allowed', Code.ROUTE), ('live_approved', Code.LIVE_NOT_APPROVED),
    ('shutdown', Code.SHUTDOWN)])
def test_safety_stop_before_dispatch(tmp_path, monkeypatch, flag, code):
    service, provider, headers, _client = setup(tmp_path, monkeypatch)
    settings = {'live_approved': True, flag: flag == 'shutdown'}
    service.controls.set(**settings)
    with TestClient(create_app(service)) as app:
        response = app.post('/v1/chat/completions', headers=headers, json=BODY)
        assert response.status_code in {403, 503}
        assert response.json()['error']['code'] == code.value
    assert provider.calls == 0


def test_unknown_cache_noop_and_unsupported_shapes_fail_closed(tmp_path, monkeypatch):
    service, provider, headers, _client = setup(tmp_path, monkeypatch)
    service.controls.set(live_approved=True)
    with TestClient(create_app(service)) as app:
        for addition in ({'tools': [{'type': 'function', 'function': {'name': 'x',
                'description': 'x', 'parameters': {}}}]},
                {'retrieved_documents': [{'content': 'x', 'source': 'source'}]},
                {'stream': True}):
            assert app.post('/v1/chat/completions', headers=headers,
                json={**BODY, **addition}).status_code == 400
        assert app.post('/v1/chat/completions', headers=headers, json=BODY).status_code == 200
    assert provider.calls == 1
    assert service.journal.records()[0]['cache_state'] == 'UNKNOWN'


def test_spend_cap_and_tenant_hold_are_atomic(tmp_path, monkeypatch):
    service, provider, headers, client = setup(tmp_path, monkeypatch)
    service.controls.set(live_approved=True)
    with service.ledger.bind(client):
        request = str(uuid4())
        service.ledger.admit(request)
        service.ledger.reserve_inception(request, 'https://api.inceptionlabs.ai/v1/chat/completions')
    with TestClient(create_app(service)) as app:
        response = app.post('/v1/chat/completions', headers=headers, json=BODY)
        assert response.status_code == 429
        assert response.json()['error']['code'] == Code.SPEND_LIMIT.value
    assert provider.calls == 0
    assert service.ledger.tenant_snapshot(client)['reserved_total_usd'] == '0.02'
    assert service.ledger.snapshot()['cap_usd'] == '1.00'


def test_provider_failures_trip_existing_breaker_without_retries(tmp_path, monkeypatch):
    service, provider, headers, _client = setup(tmp_path, monkeypatch, fail=True, clients=3)
    service.controls.set(live_approved=True)
    with TestClient(create_app(service)) as app:
        for header in headers:
            response = app.post('/v1/chat/completions', headers=header, json=BODY)
            assert response.status_code == 502
            assert PROMPT not in response.text and SECRET not in response.text
    assert provider.calls == 3 and service.breaker.open
    assert len(service.breaker_journal.records()) == 1


def test_content_blind_telemetry_and_secret_scan(tmp_path, monkeypatch):
    service, _provider, headers, _client = setup(tmp_path, monkeypatch)
    service.controls.set(live_approved=True)
    with TestClient(create_app(service)) as app:
        assert app.post('/v1/chat/completions', headers=headers, json=BODY).status_code == 200
        assert app.get('/beta/admin/metadata', headers={'Authorization': 'Bearer ' + 'Z'*48}).status_code == 401
    kept = ''.join(path.read_text(encoding='utf-8') for path in (
        service.journal.path, service.ops_journal.path, service.billing_journal.path,
        service.breaker_journal.path) if path.exists())
    assert all(item not in kept for item in (PROMPT, SECRET, 'Authorization', 'Bearer ',
        'Ordinary answer, no owner content persisted.'))
    row = service.journal.records()[0]
    with pytest.raises(ValueError, match='BETA6_TELEMETRY_REJECTED'):
        validate_record({**row, 'nested': {'messages': PROMPT}})
    assert PROMPT not in json.dumps(row)


def test_existing_provider_http_adapter_parses_bounded_reply_without_network():
    seen = []

    async def handler(request):
        seen.append((request.url.host, request.headers.get('authorization'),
                     json.loads(request.content)))
        return httpx.Response(200, json={'model': MODEL,
            'choices': [{'message': {'role': 'assistant', 'content': 'OK'},
                         'finish_reason': 'stop'}],
            'usage': {'prompt_tokens': 11, 'completion_tokens': 1, 'total_tokens': 12}})

    async def run():
        provider = InceptionProvider(transport=httpx.MockTransport(handler))
        try:
            return await provider.generate(outbound(BODY), 'synthetic-only')
        finally:
            await provider.close()

    result = asyncio.run(run())
    assert result[0] == 'OK' and result[1]['prompt_tokens'] == 11
    assert len(seen) == 1 and seen[0][0] == 'api.inceptionlabs.ai'
    assert seen[0][1] == 'Bearer synthetic-only'
    assert seen[0][2] == outbound(BODY)
