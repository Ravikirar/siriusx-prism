"""One-use finish for SYN-08/09 after an over-conservative circuit stop.

The first, pre-HTTP SYN-02 exception is retained as unclassified evidence,
not counted as a confirmed provider or transport failure.
"""
import asyncio
from decimal import Decimal
from hashlib import sha256
import json
import logging
import os
from pathlib import Path
from statistics import median
import sys

HERE = Path(__file__).resolve().parent
OUT = HERE.parent
WORKSPACE = OUT.parent
for folder in ('siriusx-optimized-beta-last-two', 'siriusx-optimized-beta-remainder',
               'siriusx-optimized-beta-resume', 'siriusx-optimized-beta-preflight',
               'siriusx-optimized-mini-tranche', 'siriusx-beta2-final-preflight',
               'siriusx-beta2-gemini38-economics-correction',
               'siriusx-beta2-gemini38-profile', 'siriusx-beta2-integrity-remediation',
               'siriusx-beta2', 'siriusx'):
    sys.path.insert(0, str(OUT/folder))

import beta_tranche as beta
import calibration
import economics_correction as economics
import live_policy
import live_run
import qualification_run
import remainder_run
from accounting import NativeSpendLedger

RUN = HERE/'run'
INDICES = (8, 9)
PRIOR_RESERVATION = Decimal('0.035160')


def prior_records():
    first = remainder_run.prior_operations()
    pins = json.loads((HERE/'PRIOR_EVIDENCE_SHA256.json').read_text(encoding='utf-8'))
    for relative, expected in pins.items():
        if sha256((WORKSPACE/relative).read_bytes()).hexdigest() != expected:
            raise calibration.Stop('PRIOR_EVIDENCE_CHANGED')
    folder = OUT/'siriusx-optimized-beta-remainder/run'
    recent = json.loads((folder/'observer/run/operations.json').read_text(encoding='utf-8'))
    state = json.loads((folder/'state.json').read_text(encoding='utf-8'))
    summary = json.loads((folder/'summary.json').read_text(encoding='utf-8'))
    if (state['stop_reason'] != 'PROVIDER_CIRCUIT_OPEN'
            or [(row['pair'], row['status']) for row in state['rows']] != [
                ('SYN-03', 'INCOMPLETE_PROVIDER_FAILURE'), ('SYN-05', 'MATCHED'),
                ('SYN-06', 'INCOMPLETE_PROVIDER_FAILURE')]
            or [(op['pair'], op['route'], op['http_status']) for op in recent] != [
                ('SYN-03', 'DIRECT', 503), ('SYN-05', 'DIRECT', 200),
                ('SYN-05', 'SIRIUSX', 200), ('SYN-06', 'DIRECT', 200),
                ('SYN-06', 'SIRIUSX', 503)]
            or summary['matched_pairs_completed'] != 1
            or summary['completed_pair_metrics'][0]['pair'] != 'SYN-05'):
        raise calibration.Stop('PRIOR_CHECKPOINT_INVALID')
    all_operations = first + recent
    if sum((Decimal(op['reserved_usd']) for op in all_operations), Decimal(0)) != PRIOR_RESERVATION:
        raise calibration.Stop('PRIOR_SPEND_CHANGED')
    return all_operations, state, summary


def confirmed_outcomes(operations):
    # The first generation ended before HTTP status and had no diagnostic
    # record. Never promote its generic protocol code to a transport finding.
    if (len(operations) != 8 or operations[0]['http_status'] is not None
            or operations[0]['error'] != 'PROVIDER_PROTOCOL_ERROR'):
        raise calibration.Stop('PRIOR_OUTCOME_INVALID')
    outcomes = tuple(op['http_status'] for op in operations[1:])
    if any(type(status) is not int for status in outcomes):
        raise calibration.Stop('PRIOR_OUTCOME_INVALID')
    return outcomes


def combined_summary(result, new_state, new_operations, old_operations, old_state,
                     old_summary, ledger, diagnostics):
    pairs = old_summary['completed_pair_metrics'] + result['completed_pair_metrics']
    direct = sum(pair['direct_input_tokens'] for pair in pairs)
    optimized = sum(pair['optimized_input_tokens'] for pair in pairs)
    gross = sum((Decimal(pair['provider_input_gross_saving_usd']) for pair in pairs), Decimal(0))
    net = sum((Decimal(pair['modelled_net_saving_usd']) for pair in pairs), Decimal(0))
    latencies = [pair['optimization_latency_ms'] for pair in pairs]
    confirmed_http_failures = sum(beta.provider_unavailable(op['http_status'])
                                  for op in old_operations + new_operations)
    new_transport_failures = sum(item['failure_classification'] == 'TRANSPORT_FAILURE'
                                 for item in diagnostics)
    incomplete = 3 + sum(row['status'] == 'INCOMPLETE_PROVIDER_FAILURE'
                         for row in new_state['rows'])
    quality_failures = old_state['quality_fail'] + new_state['quality_fail']
    incidents = sum(old_state[name] + new_state[name] for name in (
        'privacy_incidents', 'secret_incidents', 'tool_integrity_incidents'))
    passed = (result['stage'] == 'PASSED' and len(pairs) >= 2 and gross > 0 and net > 0
              and quality_failures == 0 and incidents == 0
              and all(pair['quality'] == pair['integrity'] == 'PASS'
                      and pair['optimization_latency_ms'] <= 500 for pair in pairs))
    return dict(stage='PASSED' if passed else 'STOPPED_OR_INCOMPLETE',
        stop_reason=result['stop_reason'], workloads_processed=4+len(new_state['rows']),
        matched_pairs_completed=len(pairs), incomplete_provider_pairs=incomplete,
        provider_failures=confirmed_http_failures+new_transport_failures,
        original_unclassified_pre_http_failures=1,
        total_direct_tokens=direct, total_optimized_tokens=optimized,
        total_tokens_removed=direct-optimized,
        aggregate_reduction_percent=str(Decimal(direct-optimized)*100/direct) if direct else None,
        verified_provider_input_saving_usd=str(gross), modeled_net_saving_usd=str(net),
        optimization_latency_p50_ms=median(latencies) if latencies else None,
        optimization_latency_max_ms=max(latencies) if latencies else None,
        quality_failures=quality_failures, privacy_security_incidents=incidents,
        lifetime_reserved_usd=ledger.snapshot()['lifetime_reserved_usd'],
        spending_cap_usd='1', completed_pair_metrics=pairs)


def write_summary(value):
    calibration.atomic(RUN/'combined-summary.json', value)
    lines = ['# Optimized private beta: final two workloads', '',
        'SYN-02, SYN-03 and SYN-06 remain incomplete and are excluded from savings.',
        'The original SYN-02 pre-HTTP exception is unclassified, retained as evidence, '
        'and excluded from confirmed provider-failure counts.',
        'Only SYN-08 and SYN-09 were eligible for this one-use continuation.',
        'No retries, fixture changes, policy changes or public deployment.', '']
    for label, key in (
        ('Workloads processed', 'workloads_processed'),
        ('Matched pairs completed', 'matched_pairs_completed'),
        ('Incomplete provider pairs', 'incomplete_provider_pairs'),
        ('Provider failures', 'provider_failures'),
        ('Total direct tokens', 'total_direct_tokens'),
        ('Total optimized tokens', 'total_optimized_tokens'),
        ('Total tokens removed', 'total_tokens_removed'),
        ('Aggregate reduction %', 'aggregate_reduction_percent'),
        ('Verified provider input saving', 'verified_provider_input_saving_usd'),
        ('Modeled net saving', 'modeled_net_saving_usd'),
        ('Optimization latency P50', 'optimization_latency_p50_ms'),
        ('Optimization latency max', 'optimization_latency_max_ms'),
        ('Quality failures', 'quality_failures'),
        ('Privacy/security incidents', 'privacy_security_incidents'),
        ('Spend', 'lifetime_reserved_usd')):
        lines.append(f'{label}: {value[key] if value[key] is not None else "unavailable"}')
    lines.append(f"Stop reason: {value['stop_reason'] or 'none'}")
    if value['stage'] == 'PASSED':
        lines += ['', 'OPTIMIZED PRIVATE BETA: PASSED']
    (HERE/'FINAL_TRANCHE_REPORT.md').write_text('\n'.join(lines)+'\n', encoding='utf-8')


def main():
    logging.disable(logging.CRITICAL)
    if sys.argv[1:] not in ([], ['--clipboard']):
        print('LAST_TWO_BLOCKED: INVALID_ARGUMENT', flush=True)
        return 1
    calibration.guard()
    previous, old_state, old_summary = prior_records()
    if (RUN/'start.lock').exists() or (RUN/'state.json').exists():
        print('LAST_TWO_ALREADY_STARTED: NO REPLAY', flush=True)
        return 1
    RUN.mkdir(exist_ok=True)
    descriptor = os.open(RUN/'start.lock', os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    os.close(descriptor)
    ledger = NativeSpendLedger(WORKSPACE/'outputs/siriusx-beta/run/spend.sqlite3', economics.LIMITS)
    supervisor = live_policy.LiveReadySupervisor()
    key = None
    try:
        if Decimal(ledger.snapshot()['lifetime_reserved_usd']) < Decimal('0.40915798'):
            raise calibration.Stop('SPEND_LEDGER_ROLLBACK')
        calibration.admit_campaign(ledger, 4*live_run.RESERVATION)
        supervisor.startup(warm_workers=2, timeout_seconds=15)
        if not supervisor.ready():
            raise calibration.Stop('WORKER_NOT_READY')
        live_run.RUN = RUN
        live_run.REPORT = HERE/'LAST_TWO_RUN_DETAIL.md'
        live_run.MAX_GENERATIONS = 4
        live_run.save('prompt-ready.json', dict(ready=True, pid=os.getpid(),
            model='gemini-3.8-flash', maximum_generations=4,
            tranche_subcap_usd=str(live_run.SUBCAP), worker_capacity_ready=True))
        print('SYN-08/09 only; no retries. Clipboard key is cleared after read.', flush=True)
        key = (qualification_run.read_clipboard_key() if sys.argv[1:] == ['--clipboard']
               else live_run.hidden_key())
        if not key or not key.isascii() or len(key) > 512 or any(char.isspace() for char in key):
            raise calibration.Stop('KEY_INPUT_INVALID')
        result = asyncio.run(live_run.collect(key, ledger, supervisor,
            prior_reservation=PRIOR_RESERVATION, indices=INDICES,
            historical_outcomes=confirmed_outcomes(previous),
            continue_transport_failures=True, stop_on_safety_failure=True,
            minimum_matched_pairs=1))
        state = json.loads((RUN/'state.json').read_text(encoding='utf-8'))
        operations = json.loads((RUN/'observer/run/operations.json').read_text(encoding='utf-8'))
        diagnostics = json.loads((RUN/'diagnostics.json').read_text(encoding='utf-8'))
        combined = combined_summary(result, state, operations, previous, old_state,
                                    old_summary, ledger, diagnostics)
        write_summary(combined)
        print(json.dumps({name: combined[name] for name in ('stage', 'stop_reason',
            'workloads_processed', 'matched_pairs_completed', 'provider_failures')}), flush=True)
        return 0 if combined['stage'] == 'PASSED' else 1
    except qualification_run.Stop as error:
        code = error.code if error.code in ('CLIPBOARD_HANDOFF_FAILED', 'CLIPBOARD_KEY_INVALID') else 'LOCAL_INPUT_FAILED'
        calibration.atomic(RUN/'launch-failure.json', dict(reason=code, provider_operations=0))
        print('LAST_TWO_BLOCKED: ' + code, flush=True)
        return 1
    except Exception:
        print('LAST_TWO_BLOCKED: LOCAL_POLICY_OR_INPUT_FAILURE', flush=True)
        return 1
    finally:
        key = None
        supervisor.close()
        if RUN.exists():
            live_run.RUN = RUN
            live_run.save('prompt-ready.json', dict(ready=False, pid=os.getpid(), model='gemini-3.8-flash'))


if __name__ == '__main__':
    raise SystemExit(main())
