import asyncio
from decimal import Decimal
import json
from pathlib import Path
import sys

import httpx
import pytest

OUT = Path(__file__).resolve().parents[2]
for folder in ('siriusx-optimized-beta-preflight', 'siriusx-beta2-final-preflight',
               'siriusx-beta2-gemini38-profile', 'siriusx-beta2-gemini38-economics-correction',
               'siriusx-optimized-mini-tranche', 'siriusx-beta2-integrity-remediation',
               'siriusx-beta2', 'siriusx'):
    sys.path.insert(0, str(OUT/folder))

import beta_tranche as beta
import calibration
import count_only
import high_duplicate_cohort as cohort
import native_protocol as protocol
import qualification_run as run
from accounting import NativeSpendLedger
import economics_correction as economics


class Ready:
    def ready(self):
        return True


class Counts(httpx.AsyncBaseTransport):
    def __init__(self, status_by_candidate=None):
        self.active = self.maximum = 0
        self.paths = []
        self.status_by_candidate = status_by_candidate or {}

    async def handle_async_request(self, request):
        self.active += 1
        self.maximum = max(self.maximum, self.active)
        try:
            assert request.url.path.endswith(':countTokens')
            self.paths.append(str(request.url.path))
            value = json.loads(request.content)['generateContentRequest']
            parts = value['contents'][-1]['parts'][0]['text']
            index = next(i for i in range(1, 13) if f'{i:02d}' in parts.split('Question: ')[-1])
            status = self.status_by_candidate.get(index, 200)
            await asyncio.sleep(.001)
            if status != 200:
                return httpx.Response(status, text='SECRET_PROVIDER_BODY')
            # Distinguish original and deduplicated by exact body membership.
            original = run.prepared(index)['original']
            before = {k: v for k, v in value.items() if k != 'model'} == original
            ratio = beta.candidate(index, cohort)[0]
            tokens = 3245 if before else {65: 1320, 70: 1095, 75: 988}[ratio]
            return httpx.Response(200, json={'totalTokens': tokens})
        finally:
            self.active -= 1


@pytest.fixture
def sandbox(tmp_path, monkeypatch):
    folder = tmp_path/'run'; folder.mkdir()
    (folder/'preselection.json').write_bytes((run.RUN/'preselection.json').read_bytes())
    monkeypatch.setattr(run, 'RUN', folder)
    monkeypatch.setattr(calibration, 'guard', lambda: None)
    return folder, NativeSpendLedger(tmp_path/'ledger.sqlite3', economics.LIMITS)


def test_preselection_locked_before_any_counts():
    plan = run.preselection()
    assert plan['initial'] == [1, 2, 3, 4, 5, 6]
    assert plan['initial_duplicate_unit_densities'] == [18, 20, 21, 18, 20, 21]
    assert len(set(plan['initial_styles'])) == 5
    assert plan['fallback_in_order'] == [7, 8, 9, 10, 11, 12]


def test_four_concurrent_count_requests_no_generation_and_no_mock_promotion(sandbox):
    folder, ledger = sandbox
    transport = Counts()
    state = asyncio.run(run.collect('TEST_ONLY_KEY', ledger, Ready(), transport=transport, pace=False))
    assert transport.maximum == 4
    assert all(path.endswith(':countTokens') for path in transport.paths)
    assert state['generation_calls'] == 0
    assert state['stage'] == 'BLOCKED' and len(state['candidates']) == 12
    assert state['count_operations'] == 24
    assert all(row['status'] == 'TEST_DATA_ONLY' for row in state['candidates'])
    assert Decimal(ledger.snapshot()['beta_reserved_usd']) == 0
    journal = (folder/'count-operations.json').read_text(encoding='utf-8')
    assert 'TEST_ONLY_KEY' not in journal and 'SECRET_PROVIDER_BODY' not in journal


@pytest.mark.parametrize('status', [429, 503])
def test_provider_error_rejected_without_retry_and_breaker_stops_three(sandbox, status):
    folder, ledger = sandbox
    transport = Counts({1: status, 2: status})
    state = asyncio.run(run.collect('TEST_ONLY_KEY', ledger, Ready(), transport=transport, pace=False))
    assert state['stage'] == 'STOPPED' and state['stop_reason'] == 'PROVIDER_CIRCUIT_OPEN'
    assert state['count_operations'] == len(transport.paths) == 4
    assert state['provider_failures'] == 4
    assert state['generation_calls'] == 0
    assert 'SECRET_PROVIDER_BODY' not in (folder/'count-operations.json').read_text(encoding='utf-8')


def test_exact_binding_cache_floor_economics_and_integrity():
    candidate = run.prepared(2)
    before = count_only.record_receipt(candidate['original'], 3245, 'LIVE_GEMINI_COUNT_TOKENS')
    after = count_only.record_receipt(candidate['transformed'], 1095, 'LIVE_GEMINI_COUNT_TOKENS')
    proof = beta.qualify_exact(candidate['original'], candidate['transformed'], before, after,
                              count_only, quality='PASS', added_ms=run.ESTIMATED_OPTIMIZATION_MS)
    assert proof['eligible'] and proof['cache_state'] == 'CACHE_INELIGIBLE'
    assert proof['actual_tokens_removed'] == 2150
    assert Decimal(proof['provider_gross_saving_usd']) > 0
    assert Decimal(proof['modelled_net_usd']) > 0
    assert not beta.qualify_exact(candidate['original'], candidate['transformed'],
                                  dict(before, body_sha256='0'*64), after, count_only)['eligible']
    assert not beta.qualify_exact(candidate['original'], candidate['transformed'],
                                  dict(before, tokens=4096), after, count_only)['eligible']
    assert not beta.qualify_exact(candidate['original'], candidate['transformed'],
                                  before, dict(after, tokens=1250), count_only)['eligible']
    assert not beta.qualify_exact(candidate['original'], candidate['transformed'],
                                  before, after, count_only, quality='FAIL')['eligible']
    assert not beta.qualify_exact(candidate['original'], candidate['transformed'],
                                  before, after, count_only, added_ms=501)['eligible']


def test_adaptive_fallback_stops_at_six_qualified_without_inspecting_ten_to_twelve(sandbox,
                                                                                       monkeypatch):
    folder, ledger = sandbox
    real_settle = run.settle
    prepared_ids = []
    real_prepared = run.prepared

    def tracked(index):
        prepared_ids.append(index)
        return real_prepared(index)

    def mock_qualification(candidate, before, after, supervisor, state, *, source):
        row = real_settle(candidate, before, after, supervisor, state, source=source)
        if candidate['ratio'] != 65:
            row['status'] = 'QUALIFIED'  # test-only selection simulation
            run.save('qualification-state.json', state)
        return row

    monkeypatch.setattr(run, 'prepared', tracked)
    monkeypatch.setattr(run, 'settle', mock_qualification)
    state = asyncio.run(run.collect('TEST_ONLY_KEY', ledger, Ready(), transport=Counts(), pace=False))
    assert len(state['candidates']) == 9
    assert [row['candidate'] for row in state['candidates']] == [f'SYN-{i:02d}' for i in range(1, 10)]
    assert all(index <= 9 for index in prepared_ids)
    assert state['count_operations'] == 18
    assert state['stage'] == 'BLOCKED'  # TEST_DATA cannot be live PASS


def test_rate_gate_preserves_four_per_rolling_minute():
    now = [0.0]
    async def sleep(seconds):
        now[0] += seconds
    gate = run.RateGate(clock=lambda: now[0], sleep=sleep)
    async def check():
        await gate.slots(4)
        assert now[0] == 0
        await gate.slots(2)
        assert now[0] >= 60.5
        assert len(gate.starts) == 2
    asyncio.run(check())
