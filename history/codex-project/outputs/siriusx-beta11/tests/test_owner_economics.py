"""Offline owner economic gate tests; no live provider or credential."""
import asyncio
import json
from pathlib import Path
from uuid import uuid4

import pytest
from siriusx_beta2.errors import BetaError, Code
from siriusx_beta2_stage7 import prism_gemini38_profile as profile
from siriusx_beta3.service import OwnerSupervisor
from siriusx_beta11.ledger import OwnerNativeSpendLedger
from siriusx_beta11.service import GeminiOwnerService


class Provider:
    def __init__(self):
        self.counts = 0
        self.generations = 0

    async def close(self):
        pass

    async def count(self, body, _key):
        self.counts += 1
        return max(1, len(json.dumps(body, ensure_ascii=False).encode()) // 4)

    async def generate(self, body, _key, _stream):
        self.generations += 1
        count = await self.count(body, _key)
        return ('Offline response', {'promptTokenCount': count,
            'cachedContentTokenCount': None, 'candidatesTokenCount': 2,
            'thoughtsTokenCount': None, 'totalTokenCount': count + 2},
            'gemini-3.8-flash', None, 12.0)


class ReadyOnly:
    def ready(self):
        return True

    def close(self):
        pass


def request():
    unit = ('Invoice date 2026-09-27. Preserve 50, not 500. '
            'Never exclude नमस्ते. ' + 'alpha ' * 50)
    document = {'source': 'owner_example', 'content': unit}
    return {'model': 'gemini-3.8-flash', 'messages': [
        {'role': 'system', 'content': 'Preserve exact facts and constraints.'},
        {'role': 'user', 'content': 'Summarize the retrieved evidence.'}],
        'retrieved_documents': [document.copy() for _ in range(24)],
        'max_completion_tokens': 128, 'stream': False}


def test_real_isolated_worker_economics(tmp_path: Path, monkeypatch):
    asyncio.run(_real_isolated_worker_economics(tmp_path, monkeypatch))


async def _real_isolated_worker_economics(tmp_path: Path, monkeypatch):
    monkeypatch.setenv('SIRIUSX_PARENT_LEDGER_PATH',
        str(Path(__file__).resolve().parents[2] / 'STAGING_BUDGET_LEDGER.json'))
    owner = str(uuid4())
    provider = Provider()
    supervisor = OwnerSupervisor()
    supervisor.startup(warm_workers=1, timeout_seconds=15)
    service = GeminiOwnerService(tmp_path, client_ids=(owner,), provider=provider,
        supervisor=supervisor, provider_key='OFFLINE_FIXTURE')
    service.auth.enroll(owner, 'T' * 48, ['SYN-02'])
    service.controls.set(live_approved=True)

    async def connected():
        return False

    try:
        # A warm-up job is performed before live dispatch by the desktop
        # launcher; the test exercises the same supervised callback.
        from siriusx_optimizer.plugins import PluginSpec
        warm = supervisor.call(PluginSpec(module='siriusx_beta3.worker',
            function='transform'), {'documents': request()['retrieved_documents']}, timeout_ms=500)
        assert warm.success
        supervisor.startup(warm_workers=1, timeout_seconds=15)
        _, _, _, strategy = await service.run_owner(str(uuid4()), owner, request(), False, connected)
        assert strategy == 'DEDUPLICATE'
        record = service.journal.records()[-1]
        assert record['original_tokens'] - record['forwarded_tokens'] >= 2000
        assert record['quality'] == 'PASS'
        assert float(record['modelled_net_saving_usd']) > 0
        assert provider.generations == 1
        assert service.ledger.snapshot()['lifetime_reserved_usd']
        for path in tmp_path.glob('*.jsonl'):
            value = path.read_text(encoding='utf-8')
            assert 'OFFLINE_FIXTURE' not in value
            assert 'Invoice date' not in value
            assert 'Offline response' not in value
        service.controls.set(privacy_allowed=False)
        with pytest.raises(BetaError) as blocked:
            await service.run_owner(str(uuid4()), owner, request(), False, connected)
        assert blocked.value.code is Code.PRIVACY
        assert provider.generations == 1
    finally:
        await service.close()


def test_unknown_cache_keeps_noop(tmp_path: Path, monkeypatch):
    asyncio.run(_unknown_cache_keeps_noop(tmp_path, monkeypatch))


async def _unknown_cache_keeps_noop(tmp_path: Path, monkeypatch):
    monkeypatch.setenv('SIRIUSX_PARENT_LEDGER_PATH',
        str(Path(__file__).resolve().parents[2] / 'STAGING_BUDGET_LEDGER.json'))
    owner = str(uuid4())
    provider = Provider()
    service = GeminiOwnerService(tmp_path, client_ids=(owner,), provider=provider,
        provider_key='OFFLINE_FIXTURE', supervisor=ReadyOnly())
    service.auth.enroll(owner, 'T' * 48, ['SYN-02'])
    service.controls.set(live_approved=True)

    async def connected():
        return False

    try:
        body = request()
        body['retrieved_documents'] *= 2  # Above 4,096-count threshold.
        _, _, _, strategy = await service.run_owner(str(uuid4()), owner, body, False, connected)
        assert strategy == 'NO_OP'
        assert provider.generations == 1
    finally:
        await service.close()


def test_owner_uses_shared_caps_without_resetting_history(tmp_path):
    owner = str(uuid4())
    ledger = OwnerNativeSpendLedger(tmp_path / 'spend.sqlite3', profile.LIMITS)
    ledger.clock = lambda: 1_000_000
    with ledger.bind(owner):
        for _ in range(8):
            request_id = str(uuid4())
            ledger.admit(request_id)
            assert ledger.reserve_native(request_id, profile.BASE + ':countTokens', 3300) == 0
            assert ledger.reserve_native(request_id, profile.BASE + ':generateContent', 3300) > 0
    snapshot = ledger.tenant_snapshot(owner)
    assert float(snapshot['reserved_today_usd']) > 0.03
    assert snapshot['daily_cap_usd'] == '0.25'
    assert snapshot['total_cap_usd'] == '1.00'
    assert float(ledger.snapshot()['lifetime_reserved_usd']) >= 0.20914973


def test_shared_hourly_limit_remains_hard(tmp_path):
    from dataclasses import replace
    owner = str(uuid4())
    config = replace(profile.LIMITS, maximum_hourly_provider_spend_usd='0.004')
    ledger = OwnerNativeSpendLedger(tmp_path / 'spend.sqlite3', config)
    ledger.clock = lambda: 1_000_000
    request_id = str(uuid4())
    with ledger.bind(owner):
        ledger.admit(request_id)
        with pytest.raises(BetaError) as blocked:
            ledger.reserve_native(request_id, profile.BASE + ':generateContent', 3300)
    assert blocked.value.code is Code.SPEND_LIMIT
