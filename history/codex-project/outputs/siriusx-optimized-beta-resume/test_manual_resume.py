import asyncio
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import socket
import ssl
import sys
from time import perf_counter

import httpx
import pytest

OUT = Path(__file__).resolve().parent.parent
for folder in ('siriusx-optimized-beta-resume', 'siriusx-optimized-beta-preflight',
               'siriusx-optimized-mini-tranche', 'siriusx-beta2-final-preflight',
               'siriusx-beta2-gemini38-economics-correction', 'siriusx-beta2-gemini38-profile',
               'siriusx-beta2-integrity-remediation', 'siriusx-beta2', 'siriusx'):
    sys.path.insert(0, str(OUT/folder))

import calibration
import economics_correction as economics
import live_run
import manual_resume
import mini_run as observer
import native_protocol as protocol
import provider_diagnostics as diagnostic
from accounting import NativeSpendLedger

KEY = 'TEST_ONLY_API_KEY_SECRET'
SENSITIVE = 'secret prompt नमस्ते authorization Bearer TEST_ONLY_API_KEY_SECRET'


class Ready:
    def ready(self): return True


def test_original_attempt_is_hash_pinned_and_unmodified():
    operation = manual_resume.verify_checkpoint()
    assert operation['pair'] == 'SYN-02' and operation['route'] == 'DIRECT'
    assert operation['http_status'] is None and operation['error'] == 'PROVIDER_PROTOCOL_ERROR'


def test_dns_exception_is_content_blind():
    try:
        raise httpx.ConnectError(SENSITIVE) from socket.gaierror(11001, SENSITIVE)
    except httpx.ConnectError as error:
        record = diagnostic.record(error, phase='RESPONSE_HEADERS', started=perf_counter())
    encoded = json.dumps(record, ensure_ascii=False)
    assert record['failure_classification'] == 'TRANSPORT_FAILURE'
    assert record['failure_stage'] == 'DNS'
    assert record['exception_type'] == 'httpx.ConnectError'
    assert record['os_socket_error_code'] == 11001
    assert SENSITIVE not in encoded and KEY not in encoded and 'नमस्ते' not in encoded


@pytest.mark.parametrize('exception,phase,stage', [
    (httpx.ConnectError(SENSITIVE), 'RESPONSE_HEADERS', 'TCP_CONNECT'),
    (httpx.ReadTimeout(SENSITIVE), 'RESPONSE_BODY', 'TIMEOUT'),
    (httpx.WriteError(SENSITIVE), 'RESPONSE_HEADERS', 'REQUEST_WRITE'),
    (httpx.ReadError(SENSITIVE), 'RESPONSE_BODY', 'RESPONSE_BODY'),
    (httpx.RemoteProtocolError(SENSITIVE), 'RESPONSE_HEADERS', 'CLIENT_PROTOCOL'),
])
def test_diagnostic_stage_and_message_redaction(exception, phase, stage):
    record = diagnostic.record(exception, phase=phase, started=perf_counter())
    assert record['failure_stage'] == stage
    assert record['exception_message'] != str(exception)
    assert KEY not in json.dumps(record)


def test_tls_and_http_status_are_distinct():
    try:
        raise httpx.ConnectError(SENSITIVE) from ssl.SSLError(1, SENSITIVE)
    except httpx.ConnectError as error:
        tls = diagnostic.record(error, phase='RESPONSE_HEADERS', started=perf_counter())
    http = diagnostic.record(calibration.Stop('PROVIDER_HTTP_ERROR'),
        phase='RESPONSE_HEADERS', started=perf_counter(), http_status=503)
    assert tls['failure_stage'] == 'TLS' and tls['http_status'] is None
    assert http['failure_classification'] == 'PROVIDER_UNAVAILABLE'
    assert http['failure_stage'] == 'RESPONSE_HEADERS' and http['http_status'] == 503


def test_exact_direct_body_and_exception_recorded_without_raw_data(tmp_path, monkeypatch):
    monkeypatch.setattr(calibration, 'guard', lambda: None)
    monkeypatch.setattr(observer, 'HERE', tmp_path)
    (tmp_path/'run').mkdir()
    original = live_run.qualification_run.prepared(2)['original']
    receipt = live_run.qualified_rows()['SYN-02']['original_receipt']
    ledger = NativeSpendLedger(tmp_path/'spend.sqlite3', economics.LIMITS)
    request_id = str(__import__('uuid').uuid4()); ledger.admit(request_id)
    calls, operations, diagnostics = [], [], []
    def failed(request):
        calls.append(sha256(request.content).hexdigest())
        raise httpx.ConnectError(SENSITIVE)
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(failed), trust_env=False) as client:
            with pytest.raises(calibration.Stop, match='PROVIDER_PROTOCOL_ERROR'):
                await observer.observe(client, ledger, request_id, original, KEY, operations,
                    pair='SYN-02', route='DIRECT', expected=receipt['tokens'],
                    source='LIVE_GEMINI_COUNT_TOKENS', diagnostics=diagnostics)
    asyncio.run(run())
    assert calls == [receipt['body_sha256']]
    assert len(operations) == len(diagnostics) == 1
    assert diagnostics[0]['failure_stage'] == 'TCP_CONNECT'
    persisted = (tmp_path/'run/operations.json').read_text()
    assert KEY not in persisted and SENSITIVE not in persisted
    assert Decimal(ledger.snapshot()['lifetime_reserved_usd']) <= 1


def test_manual_first_direct_503_stops_without_any_other_generation(tmp_path, monkeypatch):
    monkeypatch.setattr(calibration, 'guard', lambda: None)
    run_folder = tmp_path/'run'; run_folder.mkdir()
    monkeypatch.setattr(live_run, 'RUN', run_folder)
    monkeypatch.setattr(live_run, 'REPORT', tmp_path/'report.md')
    ledger = NativeSpendLedger(tmp_path/'spend.sqlite3', economics.LIMITS)
    calls = []
    def provider(request):
        calls.append(request.url.path)
        return httpx.Response(503, text=SENSITIVE)
    summary = asyncio.run(live_run.collect(KEY, ledger, Ready(),
        transport=httpx.MockTransport(provider), pause=0,
        prior_reservation=manual_resume.PRIOR, stop_on_first_pair_failure=True))
    diagnostics = json.loads((run_folder/'diagnostics.json').read_text())
    assert summary['stage'] == 'STOPPED' and summary['stop_reason'] == 'PROVIDER_UNAVAILABLE'
    assert summary['generation_attempts'] == len(calls) == 1
    assert summary['optimized_requests_completed'] == 0
    assert diagnostics[0]['failure_classification'] == 'PROVIDER_UNAVAILABLE'
    assert KEY not in (run_folder/'diagnostics.json').read_text()
    assert SENSITIVE not in (run_folder/'observer/run/operations.json').read_text()


def test_optimized_503_is_counted_as_unavailable_and_blocked(tmp_path):
    ledger = NativeSpendLedger(tmp_path/'spend.sqlite3', economics.LIMITS)
    state = dict(stage='STOPPED', stop_reason='PROVIDER_UNAVAILABLE',
        no_ops=0, blocked=0, quality_fail=0, privacy_incidents=0,
        tool_integrity_incidents=0, secret_incidents=0)
    rows = [dict(status='OPTIMIZED_PROVIDER_UNAVAILABLE', completed=False)]
    ops = [dict(route='SIRIUSX', attempted=True, completed=False, http_status=503,
                error='PROVIDER_HTTP_ERROR', operation='BILLABLE_GENERATION', reserved_usd='0.004395')]
    result = live_run.metrics(rows, ops, state, ledger)
    assert result['provider_unavailable'] == 1
    assert result['optimized_provider_errors'] == 1
    assert result['blocked'] == 1
