"""One-use continuation for five prequalified workloads after SYN-02 provider 503."""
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
for folder in ('siriusx-optimized-beta-remainder', 'siriusx-optimized-beta-resume',
               'siriusx-optimized-beta-preflight', 'siriusx-optimized-mini-tranche',
               'siriusx-beta2-final-preflight', 'siriusx-beta2-gemini38-economics-correction',
               'siriusx-beta2-gemini38-profile', 'siriusx-beta2-integrity-remediation',
               'siriusx-beta2', 'siriusx'):
    sys.path.insert(0, str(OUT/folder))

import beta_tranche as beta
import calibration
import economics_correction as economics
import live_policy
import live_run
import manual_resume
import qualification_run
from accounting import NativeSpendLedger, Operation

RUN = HERE/'run'
INDICES = (3, 5, 6, 8, 9)
PRIOR_RESERVATION = Decimal('0.013185')


def prior_operations():
    manual_resume.verify_checkpoint()
    pinned = json.loads((HERE/'PRIOR_EVIDENCE_SHA256.json').read_text(encoding='utf-8'))
    for relative, expected in pinned.items():
        if sha256((WORKSPACE/relative).read_bytes()).hexdigest() != expected:
            raise calibration.Stop('PRIOR_EVIDENCE_CHANGED')
    original = json.loads((OUT/'siriusx-optimized-beta-preflight/live-run/observer/run/operations.json').read_text())
    resume_dir = OUT/'siriusx-optimized-beta-resume/run'
    previous = json.loads((resume_dir/'observer/run/operations.json').read_text())
    prior_state = json.loads((resume_dir/'state.json').read_text())
    if (len(original) != 1 or len(previous) != 2 or prior_state['stage'] != 'STOPPED'
            or len(prior_state['rows']) != 1 or prior_state['rows'][0]['pair'] != 'SYN-02'
            or prior_state['rows'][0]['status'] != 'OPTIMIZED_PROVIDER_UNAVAILABLE'
            or previous[0]['pair'] != 'SYN-02' or previous[1]['pair'] != 'SYN-02'):
        raise calibration.Stop('PRIOR_CHECKPOINT_INVALID')
    # Keep status and route identities exact; the original pre-HTTP exception
    # cannot be retroactively identified more precisely.
    if (original[0]['route'] != 'DIRECT' or original[0]['http_status'] is not None
            or original[0]['error'] != 'PROVIDER_PROTOCOL_ERROR'
            or previous[0]['route'] != 'DIRECT' or previous[0]['http_status'] != 200
            or not previous[0]['completed'] or previous[1]['route'] != 'SIRIUSX'
            or previous[1]['http_status'] != 503 or previous[1]['completed']):
        raise calibration.Stop('PRIOR_CHECKPOINT_INVALID')
    operations = original + previous
    if sum((Decimal(op['reserved_usd']) for op in operations), Decimal(0)) != PRIOR_RESERVATION:
        raise calibration.Stop('PRIOR_SPEND_CHANGED')
    return operations


def historical_outcomes(operations):
    outcomes = []
    for op in operations:
        if type(op['http_status']) is int:
            outcomes.append(op['http_status'])
        elif op['error'] in ('PROVIDER_PROTOCOL_ERROR', 'PROVIDER_TIMEOUT'):
            outcomes.append('TRANSPORT_FAILURE')
        else:
            raise calibration.Stop('PRIOR_PROVIDER_OUTCOME_INVALID')
    return tuple(outcomes)


def combined_summary(result, new_state, new_operations, old_operations, ledger):
    pairs = result['completed_pair_metrics']
    direct = sum(pair['direct_input_tokens'] for pair in pairs)
    optimized = sum(pair['optimized_input_tokens'] for pair in pairs)
    gross = sum((Decimal(pair['provider_input_gross_saving_usd']) for pair in pairs), Decimal(0))
    net = sum((Decimal(pair['modelled_net_saving_usd']) for pair in pairs), Decimal(0))
    latency = [pair['optimization_latency_ms'] for pair in pairs]
    incomplete = 1 + sum(row['status'] == 'INCOMPLETE_PROVIDER_FAILURE' for row in new_state['rows'])
    failures = sum(beta.provider_unavailable(op['http_status']) or
                   op['error'] in ('PROVIDER_PROTOCOL_ERROR', 'PROVIDER_TIMEOUT')
                   for op in old_operations + new_operations)
    incidents = new_state['privacy_incidents'] + new_state['secret_incidents'] + new_state['tool_integrity_incidents']
    passed = (result['stage'] == 'PASSED' and len(pairs) >= 2 and gross > 0 and net > 0
              and new_state['quality_fail'] == 0 and incidents == 0
              and all(pair['quality'] == pair['integrity'] == 'PASS' and
                      pair['optimization_latency_ms'] <= 500 for pair in pairs))
    return dict(stage='PASSED' if passed else 'STOPPED_OR_INCOMPLETE',
        stop_reason=result['stop_reason'], workloads_processed=1+len(new_state['rows']),
        matched_pairs_completed=len(pairs), incomplete_provider_pairs=incomplete,
        provider_failures=failures, total_direct_tokens=direct, total_optimized_tokens=optimized,
        total_tokens_removed=direct-optimized,
        aggregate_reduction_percent=str(Decimal(direct-optimized)*100/direct) if direct else None,
        verified_provider_input_saving_usd=str(gross), modeled_net_saving_usd=str(net),
        optimization_latency_p50_ms=median(latency) if latency else None,
        optimization_latency_max_ms=max(latency) if latency else None,
        quality_failures=new_state['quality_fail'], privacy_security_incidents=incidents,
        lifetime_reserved_usd=ledger.snapshot()['lifetime_reserved_usd'], spending_cap_usd='1',
        completed_pair_metrics=pairs)


def write_summary(value):
    calibration.atomic(RUN/'combined-summary.json', value)
    lines = ['# Optimized private beta continuation', '',
        'SYN-02 remains incomplete and is excluded from all savings totals.',
        'Only SYN-03, SYN-05, SYN-06, SYN-08 and SYN-09 were eligible for this continuation.',
        'No retries, fixture changes, policy changes or public deployment.', '']
    for label, key in (
        ('Workloads processed', 'workloads_processed'), ('Matched pairs completed', 'matched_pairs_completed'),
        ('Incomplete provider pairs', 'incomplete_provider_pairs'), ('Provider failures', 'provider_failures'),
        ('Total direct tokens', 'total_direct_tokens'), ('Total optimized tokens', 'total_optimized_tokens'),
        ('Total tokens removed', 'total_tokens_removed'), ('Aggregate reduction %', 'aggregate_reduction_percent'),
        ('Verified provider input saving', 'verified_provider_input_saving_usd'),
        ('Modeled net saving', 'modeled_net_saving_usd'),
        ('Optimization latency P50', 'optimization_latency_p50_ms'),
        ('Optimization latency max', 'optimization_latency_max_ms'),
        ('Quality failures', 'quality_failures'), ('Privacy/security incidents', 'privacy_security_incidents'),
        ('Spend', 'lifetime_reserved_usd')):
        lines.append(f'{label}: {value[key] if value[key] is not None else "unavailable"}')
    if value['stage'] == 'PASSED':
        lines += ['', 'OPTIMIZED PRIVATE BETA: PASSED']
    (HERE/'REMAINDER_REPORT.md').write_text('\n'.join(lines)+'\n', encoding='utf-8')


def main():
    logging.disable(logging.CRITICAL)
    if sys.argv[1:] not in ([], ['--clipboard']):
        print('REMAINDER_BLOCKED: INVALID_ARGUMENT', flush=True)
        return 1
    calibration.guard()
    previous = prior_operations()
    if (RUN/'start.lock').exists() or (RUN/'state.json').exists():
        print('REMAINDER_ALREADY_STARTED: NO REPLAY', flush=True)
        return 1
    RUN.mkdir(exist_ok=True)
    descriptor = os.open(RUN/'start.lock', os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    os.close(descriptor)
    ledger = NativeSpendLedger(WORKSPACE/'outputs/siriusx-beta/run/spend.sqlite3', economics.LIMITS)
    supervisor = live_policy.LiveReadySupervisor()
    key = None
    try:
        if Decimal(ledger.snapshot()['lifetime_reserved_usd']) < Decimal('0.38718298'):
            raise calibration.Stop('SPEND_LEDGER_ROLLBACK')
        calibration.admit_campaign(ledger, 10*live_run.RESERVATION)
        supervisor.startup(warm_workers=2, timeout_seconds=15)
        if not supervisor.ready():
            raise calibration.Stop('WORKER_NOT_READY')
        live_run.RUN = RUN
        live_run.REPORT = HERE/'REMAINDER_RUN_DETAIL.md'
        live_run.MAX_GENERATIONS = 10
        live_run.save('prompt-ready.json', dict(ready=True, pid=os.getpid(),
            model='gemini-3.8-flash', maximum_generations=10,
            tranche_subcap_usd=str(live_run.SUBCAP), worker_capacity_ready=True))
        print('Five approved workloads only; no retries. Clipboard key is cleared after read.', flush=True)
        key = (qualification_run.read_clipboard_key() if sys.argv[1:] == ['--clipboard']
               else live_run.hidden_key())
        if not key or not key.isascii() or len(key) > 512 or any(char.isspace() for char in key):
            raise calibration.Stop('KEY_INPUT_INVALID')
        result = asyncio.run(live_run.collect(key, ledger, supervisor,
            prior_reservation=PRIOR_RESERVATION, indices=INDICES,
            historical_outcomes=historical_outcomes(previous), continue_transport_failures=True,
            stop_on_safety_failure=True, minimum_matched_pairs=2))
        state = json.loads((RUN/'state.json').read_text(encoding='utf-8'))
        operations = json.loads((RUN/'observer/run/operations.json').read_text(encoding='utf-8'))
        combined = combined_summary(result, state, operations, previous, ledger)
        write_summary(combined)
        print(json.dumps({key:combined[key] for key in ('stage', 'workloads_processed',
            'matched_pairs_completed', 'incomplete_provider_pairs', 'provider_failures')}), flush=True)
        return 0 if combined['stage'] == 'PASSED' else 1
    except qualification_run.Stop as error:
        code = error.code if error.code in ('CLIPBOARD_HANDOFF_FAILED', 'CLIPBOARD_KEY_INVALID') else 'LOCAL_INPUT_FAILED'
        calibration.atomic(RUN/'launch-failure.json', dict(reason=code, provider_operations=0))
        print('REMAINDER_BLOCKED: ' + code, flush=True)
        return 1
    except Exception:
        print('REMAINDER_BLOCKED: LOCAL_POLICY_OR_INPUT_FAILURE', flush=True)
        return 1
    finally:
        key = None
        supervisor.close()
        if RUN.exists():
            live_run.RUN = RUN
            live_run.save('prompt-ready.json', dict(ready=False, pid=os.getpid(), model='gemini-3.8-flash'))


if __name__ == '__main__':
    raise SystemExit(main())
