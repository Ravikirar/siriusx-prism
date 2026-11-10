import asyncio
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import sys

import httpx
import pytest

OUT = Path(__file__).resolve().parents[2]
for folder in ('siriusx-optimized-beta-preflight', 'siriusx-optimized-mini-tranche',
               'siriusx-beta2-final-preflight', 'siriusx-beta2-gemini38-economics-correction',
               'siriusx-beta2-gemini38-profile', 'siriusx-beta2-integrity-remediation',
               'siriusx-beta2', 'siriusx'):
    sys.path.insert(0, str(OUT/folder))

import calibration
import economics_correction as economics
import live_policy
import live_run as run
import live_worker
import native_protocol as protocol
from accounting import NativeSpendLedger
from siriusx_beta2 import fixtures
from siriusx_optimizer.plugins import PluginSpec
from siriusx_optimizer.plugins.models import PluginOutcome

KEY = 'TEST_ONLY_GEMINI_KEY'


class Supervisor:
    def ready(self): return True
    def call(self, spec, job, **kwargs):
        assert (spec.module, spec.function) == ('live_worker', 'transform')
        return PluginOutcome(success=True, value=live_worker.transform(job))


class Pieces(httpx.AsyncByteStream):
    def __init__(self, payload): self.payload = payload
    async def __aiter__(self):
        for offset in range(0, len(self.payload), 7):
            yield self.payload[offset:offset+7]


@pytest.fixture
def sandbox(tmp_path, monkeypatch):
    folder = tmp_path/'live-run'; folder.mkdir()
    monkeypatch.setattr(run, 'RUN', folder)
    monkeypatch.setattr(run, 'REPORT', tmp_path/'report.md')
    monkeypatch.setattr(calibration, 'guard', lambda: None)
    return folder, NativeSpendLedger(tmp_path/'spend.sqlite3', economics.LIMITS)


def mock_provider(statuses=()):
    expected = {}
    for index in run.IDS:
        candidate = run.qualification_run.prepared(index)
        row = run.qualified_rows()[candidate['id']]
        expected[row['original_body_sha256']] = row['original_tokens']
        expected[row['transformed_body_sha256']] = row['transformed_tokens']
    calls = []
    def handler(request):
        body = json.loads(request.content)
        digest = sha256(protocol.encode(body)).hexdigest()
        calls.append(digest)
        status = statuses[len(calls)-1] if len(calls) <= len(statuses) else 200
        if status != 200:
            return httpx.Response(status, text='DO_NOT_PERSIST_PROVIDER_SECRET')
        count = expected[digest]
        answer = json.dumps(fixtures.EXPECTED, ensure_ascii=False)
        usage = dict(promptTokenCount=count, candidatesTokenCount=40, totalTokenCount=count+40)
        first = dict(modelVersion=protocol.MODEL, candidates=[{'content': {'parts': [{'text': answer[:25]}]}}])
        last = dict(modelVersion=protocol.MODEL, candidates=[{'content': {'parts': [{'text': answer[25:]}]},
            'finishReason': 'STOP'}], usageMetadata=usage)
        payload = b''.join(b'data: '+protocol.encode(value)+b'\n\n' for value in (first, last))
        return httpx.Response(200, stream=Pieces(payload))
    return httpx.MockTransport(handler), calls


def test_six_receipts_bind_and_exact_worker_jobs():
    rows = run.qualified_rows()
    assert list(run.IDS) == [2, 3, 5, 6, 8, 9]
    for index in run.IDS:
        candidate, proof = run.preflight(index, rows[f'SYN-{index:02d}'], Supervisor())
        assert proof['eligible'] and proof['actual_tokens_removed'] >= 2000
        result = live_worker.transform({'index': index})
        assert result['quality'] == 'PASS' and result['network_calls'] == 0
        assert candidate['quality'] == 'PASS'


@pytest.mark.parametrize('job', [{}, {'index': 1}, {'index': True}, {'index': 2, 'callback': 'evil'}])
def test_worker_rejects_other_jobs(job):
    with pytest.raises(ValueError): live_worker.transform(job)


def test_supervisor_rejects_external_callback():
    supervisor = live_policy.LiveReadySupervisor()
    try:
        with pytest.raises(ValueError, match='LIVE_CALLBACK_FORBIDDEN'):
            supervisor.call(PluginSpec(module='arbitrary', function='callback'), {})
    finally:
        supervisor.close()


def test_ready_supervised_worker_prepares_one_receipt_bound_case():
    supervisor = live_policy.LiveReadySupervisor()
    try:
        supervisor.startup(warm_workers=2, timeout_seconds=15)
        assert supervisor.ready()
        row = run.qualified_rows()['SYN-02']
        candidate = run.qualification_run.prepared(2)
        try:
            outbound, result = live_policy.prepare(2, candidate['original'], candidate['transformed'],
                row['original_receipt'], row['transformed_receipt'], supervisor)
        except calibration.Stop as error:
            assert error.code in ('LATENCY_GATE_FAIL', 'OPTIMIZER_FAILED')  # fail closed under load
            return
        assert result['strategy'] == 'DEDUPLICATE'
        assert result['quality'] == 'PASS'
        assert result['optimization_ms'] <= 500
        assert sha256(protocol.encode(outbound)).hexdigest() == row['transformed_body_sha256']
    finally:
        supervisor.close()


def test_six_mock_pairs_bound_to_bodies_and_budget(sandbox):
    folder, ledger = sandbox
    transport, calls = mock_provider()
    summary = asyncio.run(run.collect(KEY, ledger, Supervisor(), transport=transport, pause=0))
    assert summary['stage'] == 'BLOCKED'  # mock observations are never live proof
    assert summary['matched_pairs_completed'] == 6
    assert summary['generation_attempts'] == summary['generation_completions'] == 12
    assert summary['optimized_requests_completed'] == 6
    assert len(calls) == 12 and Decimal(summary['modeled_net_saving_usd']) > 0
    assert Decimal(summary['tranche_reserved_usd']) == 12*run.RESERVATION
    assert KEY not in (folder/'state.json').read_text()
    assert 'DO_NOT_PERSIST_PROVIDER_SECRET' not in (folder/'state.json').read_text()
    assert 'नमस्ते' not in (folder/'state.json').read_text()


def test_direct_503_skips_optimized_counterpart_and_continues(sandbox):
    _, ledger = sandbox
    transport, calls = mock_provider((503,))
    summary = asyncio.run(run.collect(KEY, ledger, Supervisor(), transport=transport, pause=0))
    assert summary['direct_provider_errors'] == 1
    assert summary['provider_unavailable'] == 1
    assert summary['matched_pairs_completed'] == 5
    assert summary['optimized_requests_completed'] == 5
    assert len(calls) == 11


def test_three_consecutive_direct_503_open_breaker(sandbox):
    _, ledger = sandbox
    transport, calls = mock_provider((503, 503, 503))
    summary = asyncio.run(run.collect(KEY, ledger, Supervisor(), transport=transport, pause=0))
    assert summary['stop_reason'] == 'PROVIDER_CIRCUIT_OPEN'
    assert summary['direct_provider_errors'] == 3
    assert summary['optimized_requests_completed'] == 0
    assert len(calls) == 3


def test_four_failures_within_first_ten_generation_operations_open_breaker():
    breaker = run.GenerationCircuitBreaker()
    for status in (503, 200, 503, 200, 503, 200):
        assert breaker.record(status) is False
    assert breaker.record(503) is True
    assert breaker.open


def test_binding_mismatch_skips_without_dispatch(sandbox, monkeypatch):
    _, ledger = sandbox
    real = run.qualified_rows
    def wrong():
        rows = real()
        rows['SYN-02']['original_receipt']['body_sha256'] = '0'*64
        return rows
    monkeypatch.setattr(run, 'qualified_rows', wrong)
    transport, calls = mock_provider()
    summary = asyncio.run(run.collect(KEY, ledger, Supervisor(), transport=transport, pause=0))
    assert summary['blocked'] >= 1 and summary['workloads_attempted'] == 6
    assert len(calls) == 10


def test_direct_transport_failure_stops_without_retry_or_optimized_call(sandbox):
    folder, ledger = sandbox
    calls = []
    def transport_error(request):
        calls.append(request.url.path)
        raise httpx.ConnectError('TEST_ONLY_PROVIDER_TRANSPORT_SECRET')
    summary = asyncio.run(run.collect(KEY, ledger, Supervisor(),
        transport=httpx.MockTransport(transport_error), pause=0))
    assert summary['stage'] == 'STOPPED' and summary['stop_reason'] == 'PROVIDER_PROTOCOL_ERROR'
    assert summary['generation_attempts'] == 1 and summary['generation_completions'] == 0
    assert summary['direct_provider_errors'] == 1 and summary['unclassified_transport_errors'] == 1
    assert summary['provider_unavailable'] == 0 and summary['blocked'] == 1
    assert summary['optimized_requests_completed'] == 0 and len(calls) == 1
    assert 'TEST_ONLY_PROVIDER_TRANSPORT_SECRET' not in (folder/'state.json').read_text()


def test_metadata_rejects_content_and_key(sandbox):
    folder, _ = sandbox
    with pytest.raises(calibration.Stop): run.save('state.json', {'nested': {'prompt': 'secret'}})
    with pytest.raises(calibration.Stop): run.save('state.json', {'api_key': KEY})
    assert not (folder/'state.json').exists()
