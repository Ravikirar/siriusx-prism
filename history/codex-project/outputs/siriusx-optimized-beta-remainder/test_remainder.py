import asyncio
from decimal import Decimal
import json
from pathlib import Path
import sys

import httpx
import pytest

OUT = Path(__file__).resolve().parent.parent
for folder in ('siriusx-optimized-beta-remainder', 'siriusx-optimized-beta-resume',
               'siriusx-optimized-beta-preflight', 'siriusx-optimized-mini-tranche',
               'siriusx-beta2-final-preflight', 'siriusx-beta2-gemini38-economics-correction',
               'siriusx-beta2-gemini38-profile', 'siriusx-beta2-integrity-remediation',
               'siriusx-beta2', 'siriusx'):
    sys.path.insert(0, str(OUT/folder))
sys.path.insert(0, str(OUT/'siriusx-optimized-beta-preflight/tests'))

import calibration
import economics_correction as economics
import live_run
import remainder_run as run
from accounting import NativeSpendLedger
from test_live_beta import mock_provider, Supervisor, KEY


@pytest.fixture
def sandbox(tmp_path, monkeypatch):
    folder = tmp_path/'run'; folder.mkdir()
    monkeypatch.setattr(live_run, 'RUN', folder)
    monkeypatch.setattr(live_run, 'REPORT', tmp_path/'report.md')
    monkeypatch.setattr(live_run, 'MAX_GENERATIONS', 10)
    monkeypatch.setattr(calibration, 'guard', lambda: None)
    return folder, NativeSpendLedger(tmp_path/'spend.sqlite3', economics.LIMITS)


def collect(ledger, transport):
    return asyncio.run(live_run.collect(KEY, ledger, Supervisor(), transport=transport, pause=0,
        prior_reservation=run.PRIOR_RESERVATION, indices=run.INDICES,
        historical_outcomes=run.historical_outcomes(run.prior_operations()),
        continue_transport_failures=True, stop_on_safety_failure=True, minimum_matched_pairs=2))


def test_pinned_history_and_exact_remaining_workloads():
    operations = run.prior_operations()
    assert len(operations) == 3
    assert run.historical_outcomes(operations) == ('TRANSPORT_FAILURE', 200, 503)
    assert run.INDICES == (3, 5, 6, 8, 9)
    assert sum((Decimal(op['reserved_usd']) for op in operations), Decimal(0)) == run.PRIOR_RESERVATION


def test_breaker_carries_history_and_opens_at_four_of_first_seven():
    breaker = live_run.GenerationCircuitBreaker()
    for value in run.historical_outcomes(run.prior_operations()):
        breaker.record_transport_failure() if value == 'TRANSPORT_FAILURE' else breaker.record(value)
    for value in (200, 503, 200):
        assert not breaker.record(value)
    assert breaker.record(503)
    assert breaker.open and breaker.consecutive == 1


def test_one_direct_503_skips_pair_then_processes_other_four(sandbox):
    folder, ledger = sandbox
    transport, calls = mock_provider((503,))
    summary = collect(ledger, transport)
    state = json.loads((folder/'state.json').read_text())
    assert len(state['rows']) == 5 and state['rows'][0]['pair'] == 'SYN-03'
    assert state['rows'][0]['status'] == 'INCOMPLETE_PROVIDER_FAILURE'
    assert summary['matched_pairs_completed'] == 4 and summary['generation_attempts'] == 9
    assert len(calls) == 9
    syn02 = live_run.qualified_rows()['SYN-02']
    assert syn02['original_body_sha256'] not in calls
    assert syn02['transformed_body_sha256'] not in calls
    combined = run.combined_summary(summary, state,
        json.loads((folder/'observer/run/operations.json').read_text()), run.prior_operations(), ledger)
    assert combined['workloads_processed'] == 6
    assert combined['incomplete_provider_pairs'] == 2
    assert combined['provider_failures'] == 3
    assert combined['total_direct_tokens'] == sum(x['direct_input_tokens'] for x in summary['completed_pair_metrics'])
    assert Decimal(combined['verified_provider_input_saving_usd']) > 0


def test_third_consecutive_failure_stops_entire_remainder(sandbox):
    folder, ledger = sandbox
    transport, calls = mock_provider((503, 503))
    summary = collect(ledger, transport)
    assert summary['stop_reason'] == 'PROVIDER_CIRCUIT_OPEN'
    assert summary['generation_attempts'] == len(calls) == 2
    assert summary['optimized_requests_completed'] == 0
    assert len(json.loads((folder/'state.json').read_text())['rows']) == 2


def test_transport_failure_marks_incomplete_and_continues(sandbox):
    folder, ledger = sandbox
    normal, calls = mock_provider()
    seen = []
    async def handler(request):
        seen.append(request.url.path)
        if len(seen) == 1:
            raise httpx.ConnectError('SYNTHETIC_SECRET_DO_NOT_PERSIST')
        return await normal.handle_async_request(request)
    summary = collect(ledger, httpx.MockTransport(handler))
    assert summary['generation_attempts'] == 9
    assert summary['matched_pairs_completed'] == 4
    state = json.loads((folder/'state.json').read_text())
    assert state['rows'][0]['status'] == 'INCOMPLETE_PROVIDER_FAILURE'
    diagnostic = json.loads((folder/'diagnostics.json').read_text())
    assert diagnostic[0]['failure_classification'] == 'TRANSPORT_FAILURE'
    assert diagnostic[0]['failure_stage'] == 'TCP_CONNECT'
    assert 'SYNTHETIC_SECRET_DO_NOT_PERSIST' not in (folder/'diagnostics.json').read_text()
