"""Offline regression for the owner's blocked second same-day request."""
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from siriusx_beta2.config import BetaConfig
from siriusx_beta2.errors import BetaError, Code
from siriusx_beta6.adapter import ENDPOINT
from siriusx_beta6.ledger import InceptionSpendLedger
from siriusx_beta10.app import create_app
from siriusx_beta10.ledger import OwnerSpendLedger
from siriusx_beta10.service import InceptionOwnerService


def _reserve(ledger, owner):
    request = str(uuid4())
    with ledger.bind(owner):
        ledger.admit(request)
        return request, ledger.reserve_inception(request, ENDPOINT)


def test_beta9_daily_block_reproduced_and_beta10_preserves_history(tmp_path):
    owner = str(uuid4())
    path = tmp_path / 'spend.sqlite3'
    old = InceptionSpendLedger(path, BetaConfig())
    old.clock = lambda: 1_000_000
    _, amount = _reserve(old, owner)
    assert amount == Decimal('0.02')
    blocked_request = str(uuid4())
    with old.bind(owner):
        old.admit(blocked_request)
        with pytest.raises(BetaError) as failure:
            old.reserve_inception(blocked_request, ENDPOINT)
    assert failure.value.code is Code.SPEND_LIMIT

    current = OwnerSpendLedger(path, BetaConfig())
    current.clock = lambda: 1_000_000
    with current.bind(owner):
        assert current.reserve_inception(blocked_request, ENDPOINT) == amount
    assert current.snapshot()['beta_reserved_usd'] == '0.04'
    snapshot = current.tenant_snapshot(owner)
    assert snapshot['reserved_today_usd'] == '0.04'
    assert snapshot['daily_cap_usd'] == '0.25'
    assert snapshot['total_cap_usd'] == '1.00'


def test_shared_hourly_hard_limit_still_blocks(tmp_path):
    owner = str(uuid4())
    config = BetaConfig(maximum_hourly_provider_spend_usd='0.02')
    ledger = OwnerSpendLedger(tmp_path / 'spend.sqlite3', config)
    ledger.clock = lambda: 1_000_000
    _reserve(ledger, owner)
    with pytest.raises(BetaError) as failure:
        _reserve(ledger, owner)
    assert failure.value.code is Code.SPEND_LIMIT
    assert ledger.snapshot()['beta_reserved_usd'] == '0.02'


class FixtureProvider:
    def __init__(self):
        self.calls = 0

    async def generate(self, body, _key):
        self.calls += 1
        assert body['messages'][0]['content'] == 'SAMPLE_CONTENT_NOT_FOR_JOURNAL'
        return 'Synthetic answer', {'prompt_tokens': 9,
            'completion_tokens': 3, 'total_tokens': 12}, 'mercury-2.5', 1.0

    async def close(self):
        pass


class NoWorker:
    def ready(self):
        return False

    def close(self):
        pass


def test_two_owner_requests_noop_and_privacy_stop(tmp_path, monkeypatch):
    root = Path(__file__).resolve().parents[3]
    monkeypatch.setenv('SIRIUSX_PARENT_LEDGER_PATH',
                       str(root / 'outputs/STAGING_BUDGET_LEDGER.json'))
    owner, token = str(uuid4()), 'B' * 48
    provider = FixtureProvider()
    service = InceptionOwnerService(tmp_path, client_ids=(owner,), provider=provider,
                                    provider_key='synthetic-secret', supervisor=NoWorker())
    service.auth.enroll(owner, token, ['SYN-02'])
    service.controls.set(live_approved=True)
    body = {'model': 'mercury-2.5', 'messages': [{'role': 'user',
        'content': 'SAMPLE_CONTENT_NOT_FOR_JOURNAL'}], 'max_completion_tokens': 512}
    headers = {'Authorization': f'Bearer {owner}.{token}'}
    with TestClient(create_app(service)) as app:
        assert app.get('/health/ready').json()['version'] == '0.1.0-beta.10'
        for _ in range(2):
            result = app.post('/v1/chat/completions', json=body, headers=headers)
            assert result.status_code == 200
            assert result.json()['strategy'] == 'NO_OP'
        service.controls.set(privacy_allowed=False)
        assert app.post('/v1/chat/completions', json=body, headers=headers).status_code == 403
    assert provider.calls == 2
    assert service.ledger.tenant_snapshot(owner)['reserved_today_usd'] == '0.04'
    for path in tmp_path.glob('*.jsonl'):
        data = path.read_text(encoding='utf-8')
        assert 'SAMPLE_CONTENT_NOT_FOR_JOURNAL' not in data
        assert 'Synthetic answer' not in data
        assert 'synthetic-secret' not in data
        assert 'Authorization' not in data


def test_only_one_owner_identity_is_accepted(tmp_path):
    with pytest.raises(ValueError, match='BETA10_OWNER_ONLY'):
        InceptionOwnerService(tmp_path, client_ids=(str(uuid4()), str(uuid4())),
                              provider=FixtureProvider(), supervisor=NoWorker())


def test_wrong_provider_endpoint_never_reserves(tmp_path):
    owner = str(uuid4())
    ledger = OwnerSpendLedger(tmp_path / 'spend.sqlite3', BetaConfig())
    request = str(uuid4())
    with ledger.bind(owner):
        ledger.admit(request)
        with pytest.raises(BetaError) as failure:
            ledger.reserve_inception(request, 'https://invalid.example')
    assert failure.value.code is Code.ROUTE
    assert ledger.snapshot()['beta_dispatches'] == 0
