import asyncio
from decimal import Decimal
import json
from pathlib import Path
import sys

import pytest

OUT = Path(__file__).resolve().parent.parent
for folder in ('siriusx-optimized-beta-last-two', 'siriusx-optimized-beta-remainder',
               'siriusx-optimized-beta-resume', 'siriusx-optimized-beta-preflight',
               'siriusx-optimized-mini-tranche', 'siriusx-beta2-final-preflight',
               'siriusx-beta2-gemini38-economics-correction',
               'siriusx-beta2-gemini38-profile', 'siriusx-beta2-integrity-remediation',
               'siriusx-beta2', 'siriusx'):
    sys.path.insert(0, str(OUT/folder))
sys.path.insert(0, str(OUT/'siriusx-optimized-beta-preflight/tests'))

import calibration
import economics_correction as economics
import live_run
import last_two_run as run
from accounting import NativeSpendLedger
from test_live_beta import mock_provider, Supervisor, KEY


@pytest.fixture
def sandbox(tmp_path, monkeypatch):
    folder = tmp_path/'run'; folder.mkdir()
    monkeypatch.setattr(live_run, 'RUN', folder)
    monkeypatch.setattr(live_run, 'REPORT', tmp_path/'report.md')
    monkeypatch.setattr(live_run, 'MAX_GENERATIONS', 4)
    monkeypatch.setattr(calibration, 'guard', lambda: None)
    return folder, NativeSpendLedger(tmp_path/'spend.sqlite3', economics.LIMITS)


def collect(ledger, transport, old):
    return asyncio.run(live_run.collect(KEY, ledger, Supervisor(), transport=transport, pause=0,
        prior_reservation=run.PRIOR_RESERVATION, indices=run.INDICES,
        historical_outcomes=run.confirmed_outcomes(old),
        continue_transport_failures=True, stop_on_safety_failure=True,
        minimum_matched_pairs=1))


def test_pinned_history_keeps_original_unclassified():
    operations, state, summary = run.prior_records()
    assert run.INDICES == (8, 9)
    assert len(operations) == 8
    assert sum((Decimal(op['reserved_usd']) for op in operations), Decimal(0)) == run.PRIOR_RESERVATION
    assert operations[0]['http_status'] is None
    assert run.confirmed_outcomes(operations) == (200, 503, 503, 200, 200, 200, 503)
    assert state['rows'][1]['pair'] == summary['completed_pair_metrics'][0]['pair'] == 'SYN-05'


def test_fourth_confirmed_provider_failure_stops_before_siriusx(sandbox):
    folder, ledger = sandbox
    old, _, _ = run.prior_records()
    transport, calls = mock_provider((503,))
    summary = collect(ledger, transport, old)
    assert summary['stop_reason'] == 'PROVIDER_CIRCUIT_OPEN'
    assert summary['generation_attempts'] == len(calls) == 1
    rows = json.loads((folder/'state.json').read_text())['rows']
    assert [(row['pair'], row['status']) for row in rows] == [
        ('SYN-08', 'INCOMPLETE_PROVIDER_FAILURE')]


def test_two_new_pairs_add_only_completed_pair_savings(sandbox):
    folder, ledger = sandbox
    old, old_state, old_summary = run.prior_records()
    transport, calls = mock_provider()
    summary = collect(ledger, transport, old)
    assert len(calls) == 4
    assert summary['matched_pairs_completed'] == 2
    state = json.loads((folder/'state.json').read_text())
    new = json.loads((folder/'observer/run/operations.json').read_text())
    diagnostics = json.loads((folder/'diagnostics.json').read_text())
    combined = run.combined_summary({**summary, 'stage': 'PASSED'}, state, new,
                                    old, old_state, old_summary, ledger, diagnostics)
    assert combined['stage'] == 'PASSED'
    assert combined['matched_pairs_completed'] == 3
    assert combined['incomplete_provider_pairs'] == 3
    assert combined['provider_failures'] == 3
    assert combined['original_unclassified_pre_http_failures'] == 1
    assert combined['workloads_processed'] == 6
    assert combined['total_direct_tokens'] == sum(
        pair['direct_input_tokens'] for pair in combined['completed_pair_metrics'])
    assert Decimal(combined['modeled_net_saving_usd']) > 0
