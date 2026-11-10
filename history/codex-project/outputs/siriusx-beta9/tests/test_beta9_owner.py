"""Offline owner regression; no provider calls or real credentials."""
import asyncio
import json
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient
from siriusx_beta2.errors import BetaError
from siriusx_beta8.response import ResponseValidationError
from siriusx_beta9.app import create_app
from siriusx_beta9.owner_activation import reactivate_local_owner
from siriusx_beta9.provider import InceptionOwnerProvider
from siriusx_beta9.response import normalize
from siriusx_beta9.service import InceptionOwnerService


class Exchange:
    def __init__(self, value):
        self.response = httpx.Response(200, json=value)
        self.closed = False

    async def aclose(self):
        self.closed = True
        await self.response.aclose()


class NoWorker:
    def ready(self):
        return False

    def close(self):
        pass


def response(content='offline answer', finish='stop'):
    return {'model': 'mercury-2.5', 'choices': [{'index': 0,
        'message': {'role': 'assistant', 'content': content}, 'finish_reason': finish}],
        'usage': {'prompt_tokens': 10, 'completion_tokens': 5, 'total_tokens': 15}}


def test_real_failure_shape_is_classified_without_response_values():
    value = response(None, 'length')
    value['choices'][0]['message']['private_secret'] = 'DONT_PERSIST_THIS'
    with pytest.raises(ResponseValidationError) as error:
        normalize(value)
    assert error.value.diagnostic.validation_code == 'OUTPUT_BUDGET_EXHAUSTED'
    assert 'DONT_PERSIST_THIS' not in json.dumps(error.value.diagnostic.as_record())


def test_provider_adds_instant_mode_without_changing_request_or_secret():
    provider = InceptionOwnerProvider()
    exchange = Exchange(response())
    body = {'model': 'mercury-2.5', 'messages': [{'role': 'user', 'content': 'test'}],
            'max_completion_tokens': 512}
    seen = []

    async def open_local(_route, wire, authorization, *, stream):
        seen.append((json.loads(wire), authorization, stream))
        return exchange

    provider.http.open = open_local

    async def execute():
        try:
            return await provider.generate(body, 'synthetic-secret')
        finally:
            await provider.close()

    result = asyncio.run(execute())
    assert result[0] == 'offline answer' and exchange.closed
    assert body.get('reasoning_effort') is None
    assert seen[0][0] == {**body, 'reasoning_effort': 'instant'}
    assert seen[0][1] == 'Bearer synthetic-secret' and not seen[0][2]


def test_owner_gateway_noop_privacy_and_no_secret_storage(tmp_path, monkeypatch):
    from pathlib import Path
    root = Path(__file__).resolve().parents[3]
    monkeypatch.setenv('SIRIUSX_PARENT_LEDGER_PATH',
        str(root / 'outputs/STAGING_BUDGET_LEDGER.json'))
    owner, token = str(uuid4()), 'A' * 48
    provider = InceptionOwnerProvider()
    exchange = Exchange(response())
    seen = []

    async def open_local(_route, wire, _authorization, *, stream):
        seen.append(json.loads(wire))
        return exchange

    provider.http.open = open_local
    service = InceptionOwnerService(tmp_path, client_ids=(owner,),
        provider=provider, provider_key='synthetic-secret', supervisor=NoWorker())
    service.auth.enroll(owner, token, ['SYN-02'])
    service.controls.set(live_approved=True, privacy_allowed=False)
    body = {'model': 'mercury-2.5', 'messages': [{'role': 'user',
        'content': 'DONT_PERSIST_THIS'}], 'max_completion_tokens': 512}
    headers = {'Authorization': f'Bearer {owner}.{token}'}
    with TestClient(create_app(service)) as app:
        assert app.get('/health/ready').json()['version'] == '0.1.0-beta.9'
        blocked = app.post('/v1/chat/completions', json=body, headers=headers)
        assert blocked.status_code == 403 and not seen
        service.controls.set(privacy_allowed=True)
        success = app.post('/v1/chat/completions', json=body, headers=headers)
        assert success.status_code == 200
        assert success.json()['strategy'] == 'NO_OP'
        assert success.json()['choices'][0]['message']['content'] == 'offline answer'
    assert seen[0]['messages'] == body['messages']
    assert seen[0]['reasoning_effort'] == 'instant'
    assert 'DONT_PERSIST_THIS' not in service.journal.path.read_text()
    assert 'synthetic-secret' not in service.journal.path.read_text()


def test_budget_exhaustion_rejected_and_metadata_only(tmp_path, monkeypatch):
    from pathlib import Path
    root = Path(__file__).resolve().parents[3]
    monkeypatch.setenv('SIRIUSX_PARENT_LEDGER_PATH',
        str(root / 'outputs/STAGING_BUDGET_LEDGER.json'))
    owner, token = str(uuid4()), 'B' * 48
    provider = InceptionOwnerProvider()
    exchange = Exchange(response(None, 'length'))

    async def open_local(_route, _wire, _authorization, *, stream):
        return exchange

    provider.http.open = open_local
    service = InceptionOwnerService(tmp_path, client_ids=(owner,),
        provider=provider, provider_key='synthetic-secret', supervisor=NoWorker())
    service.auth.enroll(owner, token, ['SYN-02'])
    service.controls.set(live_approved=True)
    with TestClient(create_app(service)) as app:
        result = app.post('/v1/chat/completions', json={'model': 'mercury-2.5',
            'messages': [{'role': 'user', 'content': 'DONT_PERSIST_THIS'}]},
            headers={'Authorization': f'Bearer {owner}.{token}'})
    assert result.status_code == 502 and exchange.closed
    assert service.validation_journal.budget_count() == 1
    assert 'DONT_PERSIST_THIS' not in (tmp_path / 'output-budget-beta9.jsonl').read_text()
    assert not service.controls.read()['shutdown']


def test_explicit_reactivation_reuses_id_and_invalidates_old_token(tmp_path, monkeypatch):
    from pathlib import Path

    from siriusx_beta2.controls import AuthStore, Controls
    root = Path(__file__).resolve().parents[3]
    monkeypatch.setenv('SIRIUSX_PARENT_LEDGER_PATH',
        str(root / 'outputs/STAGING_BUDGET_LEDGER.json'))
    owner, old_token = str(uuid4()), 'O' * 48
    auth = AuthStore(tmp_path / 'auth-verifiers.json')
    auth.enroll(owner, old_token, ['SYN-02'])
    auth.revoke(owner)
    controls = Controls(tmp_path / 'controls.json')
    controls.set(privacy_allowed=False)
    with pytest.raises(BetaError):
        reactivate_local_owner(tmp_path, owner)
    assert auth._read()[owner]['revoked']
    controls.set(privacy_allowed=True)
    reactivate_local_owner(tmp_path, owner)
    assert set(auth._read()) == {owner}
    assert not auth._read()[owner]['revoked']
    with pytest.raises(BetaError):
        auth.authenticate(f'Bearer {owner}.{old_token}')
    assert old_token not in auth.path.read_text()
    with pytest.raises(BetaError):
        reactivate_local_owner(tmp_path, owner)
