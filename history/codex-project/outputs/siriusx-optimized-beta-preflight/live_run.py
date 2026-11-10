"""Single-use, receipt-bound six-workload live beta. No retry or public gateway change."""
import asyncio
from decimal import Decimal
import getpass
from hashlib import sha256
import json
import logging
import os
from pathlib import Path
import sys
from statistics import median
from time import perf_counter
from uuid import uuid4
import warnings

import httpx

HERE = Path(__file__).resolve().parent
OUT = HERE.parent
WORKSPACE = OUT.parent
for folder in ('siriusx-optimized-beta-preflight', 'siriusx-optimized-mini-tranche',
               'siriusx-beta2-final-preflight', 'siriusx-beta2-gemini38-economics-correction',
               'siriusx-beta2-gemini38-profile', 'siriusx-beta2-integrity-remediation',
               'siriusx-beta2', 'siriusx'):
    sys.path.insert(0, str(OUT/folder))

import beta_tranche as beta
import calibration
import economics_correction as economics
import live_policy
import mini_metadata
import mini_policy
import mini_run as observer
import native_protocol as protocol
import qualification_run
from accounting import NativeSpendLedger, Operation
from siriusx_beta2.errors import BetaError

IDS = (2, 3, 5, 6, 8, 9)
ALLOWED_IDS = IDS
RUN = HERE/'live-run'
REPORT = OUT/'OPTIMIZED_LIVE_BETA_REPORT.md'
MAX_GENERATIONS = 12
SUBCAP = beta.TRANCHE_SUBCAP_USD
RESERVATION = beta.PER_GENERATION_RESERVATION_USD
PAUSE_SECONDS = 15

mini_metadata.LABELS.update({f'SYN-{index:02d}' for index in IDS})


class GenerationCircuitBreaker(beta.ProviderCircuitBreaker):
    """Four failures in the rolling ten generations, even before ten exist."""
    def record(self, status):
        result = super().record(status)
        if sum(self.recent) >= 4:
            self.open = True
        return result or self.open

    def record_transport_failure(self):
        if self.open:
            return True
        self.recent.append(True)
        self.consecutive += 1
        self.open = self.consecutive >= 3 or sum(self.recent) >= 4
        return self.open


def save(name, value):
    if name not in ('state.json', 'budget.json', 'prompt-ready.json', 'diagnostics.json'):
        raise calibration.Stop('JOURNAL_NAME_INVALID')
    # Only fixed, metadata-only fields are placed in these journals. Reject
    # accidental content-bearing additions before a disk write.
    forbidden = {'prompt', 'messages', 'content', 'authorization', 'api_key',
                 'secret', 'embedding', 'response_body', 'output_text', 'raw_response'}
    def check(item):
        if type(item) is dict:
            if any(str(key).lower() in forbidden for key in item):
                raise calibration.Stop('METADATA_REJECTED')
            for child in item.values(): check(child)
        elif type(item) is list:
            for child in item: check(child)
        elif type(item) is str and len(item) > 160:
            raise calibration.Stop('METADATA_REJECTED')
    check(value)
    calibration.atomic(RUN/name, value)


def qualified_rows():
    source = json.loads((HERE/'run/qualification-state.json').read_text(encoding='utf-8'))
    if source.get('stage') != 'PASSED' or source.get('source') != 'LIVE_GEMINI_COUNT_TOKENS':
        raise calibration.Stop('QUALIFICATION_CHECKPOINT_INVALID')
    chosen = {row['candidate']: row for row in source['candidates'] if row['status'] == 'QUALIFIED'}
    if set(chosen) != {f'SYN-{index:02d}' for index in ALLOWED_IDS}:
        raise calibration.Stop('QUALIFICATION_CHECKPOINT_INVALID')
    return chosen


def preflight(index, row, supervisor):
    candidate = qualification_run.prepared(index)
    before, after = row['original_receipt'], row['transformed_receipt']
    if (row.get('status') != 'QUALIFIED' or row.get('quality') != 'PASS'
            or row.get('cache_state') != 'CACHE_INELIGIBLE'
            or before.get('source') != 'LIVE_GEMINI_COUNT_TOKENS'
            or after.get('source') != 'LIVE_GEMINI_COUNT_TOKENS'
            or candidate['quality'] != 'PASS'
            or row['original_body_sha256'] != before['body_sha256']
            or row['transformed_body_sha256'] != after['body_sha256']
            or candidate['id'] != row['candidate']
            or sha256(protocol.encode(candidate['original'])).hexdigest() != before['body_sha256']
            or sha256(protocol.encode(candidate['transformed'])).hexdigest() != after['body_sha256']):
        raise calibration.Stop('CANDIDATE_BINDING_CHANGED')
    calibration.guard()
    proof = beta.qualify_exact(candidate['original'], candidate['transformed'], before, after,
        __import__('count_only'), quality=candidate['quality'], capacity_ready=supervisor.ready(),
        added_ms=row['estimated_optimization_ms'])
    if (not proof.get('eligible') or proof.get('cache_state') != 'CACHE_INELIGIBLE'
            or proof.get('actual_tokens_removed', 0) < 2000 or not supervisor.ready()):
        raise calibration.Stop('OPTIMIZATION_GATE_NOT_PASSED')
    return candidate, proof


def tranche_reserved(operations):
    return sum((Decimal(op['reserved_usd']) for op in operations
                if op['operation'] == Operation.GENERATION.value), Decimal(0))


def ensure_budget(ledger, operations, *, prior_reservation=Decimal(0)):
    if (len(operations) >= MAX_GENERATIONS or
            prior_reservation + tranche_reserved(operations) + RESERVATION > SUBCAP):
        raise calibration.Stop('TRANCHE_SPENDING_CAP')
    current = ledger.snapshot()
    if Decimal(current['lifetime_reserved_usd']) + RESERVATION > Decimal('1'):
        raise calibration.Stop('STAGING_SPENDING_CAP')
    return current


def metrics(rows, operations, state, ledger):
    completed = [beta.completed_pair(row) for row in rows]
    completed = [item for item in completed if item is not None]
    gross = sum((Decimal(item['provider_input_gross_saving_usd']) for item in completed), Decimal(0))
    net = sum((Decimal(item['modelled_net_saving_usd']) for item in completed), Decimal(0))
    execution = sum((Decimal(item['siriusx_execution_cost_usd']) for item in completed), Decimal(0))
    baseline = sum((Decimal(item['baseline_input_usd']) for item in completed), Decimal(0))
    policy_baseline = sum((Decimal(item['policy_baseline_usd']) for item in completed), Decimal(0))
    before = sum(item['direct_input_tokens'] for item in completed)
    after = sum(item['optimized_input_tokens'] for item in completed)
    latency = [item['optimization_latency_ms'] for item in completed]
    provider_http_errors = [op for op in operations if beta.provider_unavailable(op['http_status'])]
    unknown_transport_errors = [op for op in operations if op['attempted'] and
        op['error'] in ('PROVIDER_PROTOCOL_ERROR', 'PROVIDER_TIMEOUT')]
    unresolved = sum(row['status'] in ('PENDING', 'DIRECT_PASSED', 'OPTIMIZED_PROVIDER_UNAVAILABLE',
                                      'INCOMPLETE_PROVIDER_FAILURE')
                     for row in rows) if state['stage'] != 'RUNNING' else 0
    return dict(stage=state['stage'], stop_reason=state['stop_reason'],
        workloads_attempted=len(rows), matched_pairs_completed=len(completed),
        provider_unavailable=sum(row['status'] in ('PROVIDER_UNAVAILABLE', 'OPTIMIZED_PROVIDER_UNAVAILABLE',
                                                  'INCOMPLETE_PROVIDER_FAILURE')
                                 for row in rows),
        direct_provider_errors=sum(op['route'] == 'DIRECT' and op['attempted'] and
            (beta.provider_unavailable(op['http_status']) or op['error'] in ('PROVIDER_PROTOCOL_ERROR', 'PROVIDER_TIMEOUT')) for op in operations),
        optimized_provider_errors=sum(op['route'] == 'SIRIUSX' and op['attempted'] and
            (beta.provider_unavailable(op['http_status']) or op['error'] in ('PROVIDER_PROTOCOL_ERROR', 'PROVIDER_TIMEOUT')) for op in operations),
        unclassified_transport_errors=len(unknown_transport_errors),
        optimized_requests_completed=sum(op['route'] == 'SIRIUSX' and op['completed'] for op in operations),
        no_ops=state['no_ops'], blocked=state['blocked']+unresolved,
        baseline_input_tokens=before, optimized_input_tokens=after, tokens_removed=before-after,
        aggregate_reduction_percent=str(Decimal(before-after)*100/before) if before else None,
        verified_provider_input_saving_usd=str(gross),
        verified_saving_percent=str(gross*100/baseline) if baseline else None,
        siriusx_execution_cost_usd=str(execution), modeled_net_saving_usd=str(net),
        modeled_net_saving_percent=str(net*100/policy_baseline) if policy_baseline else None,
        optimization_latency_p50_ms=median(latency) if latency else None,
        optimization_latency_max_ms=max(latency) if latency else None,
        quality_pass=len(completed), quality_fail=state['quality_fail'],
        provider_failures=len(provider_http_errors)+len(unknown_transport_errors),
        confirmed_http_429_5xx=len(provider_http_errors), privacy_incidents=state['privacy_incidents'],
        tool_integrity_incidents=state['tool_integrity_incidents'],
        secret_incidents=state['secret_incidents'],
        generation_attempts=sum(op['attempted'] for op in operations),
        generation_completions=sum(op['completed'] for op in operations),
        tranche_reserved_usd=str(tranche_reserved(operations)),
        lifetime_reserved_usd=ledger.snapshot()['lifetime_reserved_usd'],
        spending_cap_usd='1', completed_pair_metrics=completed)


def write_report(summary):
    fields = (
        ('Workloads attempted', 'workloads_attempted'), ('Matched pairs completed', 'matched_pairs_completed'),
        ('Provider unavailable', 'provider_unavailable'), ('Optimized requests completed', 'optimized_requests_completed'),
        ('DIRECT provider errors', 'direct_provider_errors'), ('Optimized provider errors', 'optimized_provider_errors'),
        ('Unclassified transport/protocol errors', 'unclassified_transport_errors'),
        ('NO_OP', 'no_ops'), ('Blocked', 'blocked'), ('Baseline input tokens', 'baseline_input_tokens'),
        ('Optimized input tokens', 'optimized_input_tokens'), ('Tokens removed', 'tokens_removed'),
        ('Aggregate reduction', 'aggregate_reduction_percent'),
        ('Verified provider input saving', 'verified_provider_input_saving_usd'),
        ('Verified saving %', 'verified_saving_percent'), ('SiriusX execution cost', 'siriusx_execution_cost_usd'),
        ('Modeled net saving', 'modeled_net_saving_usd'), ('Modeled net saving %', 'modeled_net_saving_percent'),
        ('Optimization latency P50', 'optimization_latency_p50_ms'),
        ('Optimization latency max', 'optimization_latency_max_ms'), ('Quality PASS', 'quality_pass'),
        ('Quality FAIL', 'quality_fail'), ('Provider failures', 'provider_failures'),
        ('Privacy incidents', 'privacy_incidents'), ('Tool-integrity incidents', 'tool_integrity_incidents'),
        ('Secret incidents', 'secret_incidents'), ('Spend', 'lifetime_reserved_usd'))
    lines = ['# LIVE OPTIMIZED BETA', '', f"Status: {summary['stage']}; stop reason: {summary['stop_reason'] or 'none'}.",
             'Six prequalified public synthetic workloads only. No retries, no public deployment, RC1 unchanged.',
             'Provider input saving uses the configured paid input rate, not invoice reconciliation. Cache savings are not claimed.', '']
    lines += [f'{label}: {summary[key] if summary[key] is not None else "unavailable"}' for label, key in fields]
    lines += [f"Confirmed HTTP 429/5xx: {summary['confirmed_http_429_5xx']}"]
    if summary['unclassified_transport_errors']:
        lines += ['DIRECT transport/protocol failure had no observed HTTP status; root cause is unverified. '
                  'It is not classified as provider unavailability, SiriusX optimization failure, quality failure, '
                  'cache failure, or economic failure. No retry occurred.']
    lines += ['', f"Generation attempts/completions: {summary['generation_attempts']}/{summary['generation_completions']}",
              f"New tranche reservation: ${summary['tranche_reserved_usd']} / ${SUBCAP}",
              f"Shared staging reservation: ${summary['lifetime_reserved_usd']} / $1", '',
              '| Workload | DIRECT input | SiriusX input | Removed | Reduction % | Input saving $ | Modeled net $ | Optimization ms | Quality/integrity |',
              '|---|---:|---:|---:|---:|---:|---:|---:|---|']
    for item in summary['completed_pair_metrics']:
        lines.append(f"| {item['pair']} | {item['direct_input_tokens']} | {item['optimized_input_tokens']} | "
            f"{item['removed_tokens']} | {item['reduction_percent']} | ${item['provider_input_gross_saving_usd']} | "
            f"${item['modelled_net_saving_usd']} | {item['optimization_latency_ms']:.2f} | PASS/PASS |")
    if summary['stage'] == 'PASSED':
        lines += ['', 'OPTIMIZED PRIVATE BETA: PASSED', 'LIVE SAVINGS VERIFIED']
    calibration.atomic(RUN/'summary.json', summary)
    REPORT.write_text('\n'.join(lines)+'\n', encoding='utf-8')


async def collect(key, ledger, supervisor, *, transport=None, pause=PAUSE_SECONDS,
                  prior_reservation=Decimal(0), stop_on_first_pair_failure=False,
                  indices=IDS, historical_outcomes=(), continue_transport_failures=False,
                  stop_on_safety_failure=False, minimum_matched_pairs=1):
    if (type(indices) is not tuple or not indices or len(set(indices)) != len(indices)
            or any(type(i) is not int or i not in ALLOWED_IDS for i in indices)
            or type(historical_outcomes) is not tuple or len(historical_outcomes) > 10
            or any(type(value) is not int and value != 'TRANSPORT_FAILURE' for value in historical_outcomes)
            or type(minimum_matched_pairs) is not int or not 1 <= minimum_matched_pairs <= len(indices)):
        raise calibration.Stop('CAMPAIGN_SELECTION_INVALID')
    chosen = qualified_rows()
    observer.MAX_OPERATIONS, observer.MAX_GENERATIONS = MAX_GENERATIONS, MAX_GENERATIONS
    # Repoint the existing observer to a fresh journal directory via a narrow
    # staging wrapper; no frozen source is edited.
    observer.HERE = RUN/'observer'
    (observer.HERE/'run').mkdir(parents=True, exist_ok=True)
    state = dict(stage='RUNNING', source='LIVE' if transport is None else 'TEST_DATA',
        stop_reason=None, rows=[], no_ops=0, blocked=0,
        quality_fail=0, privacy_incidents=0, tool_integrity_incidents=0, secret_incidents=0)
    operations = []
    diagnostics = []
    budget_before = ledger.snapshot()
    breaker = GenerationCircuitBreaker()
    for outcome in historical_outcomes:
        if outcome == 'TRANSPORT_FAILURE':
            breaker.record_transport_failure()
        else:
            breaker.record(outcome)
    last_start = None
    save('state.json', state)
    save('diagnostics.json', diagnostics)

    async def generation(client, request_id, native, pair, route, expected, **kwargs):
        nonlocal last_start
        calibration.guard()
        if breaker.open:
            raise calibration.Stop('PROVIDER_CIRCUIT_OPEN')
        ensure_budget(ledger, operations, prior_reservation=prior_reservation)
        if last_start is not None:
            await asyncio.sleep(max(0, pause - (perf_counter()-last_start)))
        last_start = perf_counter()
        old_count = len(operations)
        old_diagnostics = len(diagnostics)
        try:
            result = await observer.observe(client, ledger, request_id, native, key, operations,
                pair=pair, route=route, expected=expected, source='LIVE_GEMINI_COUNT_TOKENS',
                diagnostics=diagnostics, **kwargs)
        except calibration.Stop as error:
            save('diagnostics.json', diagnostics)
            if len(operations) == old_count:
                raise
            op = operations[-1]
            if beta.provider_unavailable(op['http_status']):
                breaker.record(op['http_status'])
                return None
            if (continue_transport_failures and op['error'] in ('PROVIDER_TIMEOUT', 'PROVIDER_PROTOCOL_ERROR')
                    and len(diagnostics) == old_diagnostics + 1
                    and diagnostics[-1]['failure_classification'] == 'TRANSPORT_FAILURE'
                    and (diagnostics[-1]['exception_type'].startswith('httpx.') or
                         diagnostics[-1]['exception_type'] in ('builtins.TimeoutError',
                            'builtins.OSError', 'builtins.ConnectionError', 'builtins.ValueError',
                            'json.decoder.JSONDecodeError', 'builtins.UnicodeDecodeError'))):
                breaker.record_transport_failure()
                return None
            raise
        if len(operations) != old_count+1:
            raise calibration.Stop('GENERATION_JOURNAL_INVALID')
        breaker.record(operations[-1]['http_status'])
        return result

    try:
        async with httpx.AsyncClient(transport=transport, timeout=30, trust_env=False,
                                     follow_redirects=False) as client:
            for index in indices:
                if breaker.open:
                    state['stop_reason'] = 'PROVIDER_CIRCUIT_OPEN'
                    break
                label = f'SYN-{index:02d}'
                row = dict(pair=label, status='PENDING', direct=None, optimized=None,
                    before_receipt=chosen[label]['original_receipt'],
                    after_receipt=chosen[label]['transformed_receipt'], economics=None, completed=False)
                state['rows'].append(row); save('state.json', state)
                try:
                    candidate, proof = preflight(index, chosen[label], supervisor)
                except qualification_run.Stop:
                    row['status'] = 'BLOCKED_BINDING'; state['blocked'] += 1
                    save('state.json', state)
                    if stop_on_safety_failure:
                        state.update(stage='STOPPED', stop_reason='CANDIDATE_BINDING_CHANGED'); break
                    if stop_on_first_pair_failure and index == IDS[0]:
                        state.update(stage='STOPPED', stop_reason='CANDIDATE_BINDING_CHANGED'); break
                    continue
                except calibration.Stop as error:
                    if error.code not in ('CANDIDATE_BINDING_CHANGED', 'OPTIMIZATION_GATE_NOT_PASSED'):
                        raise
                    row['status'] = 'BLOCKED_PRECHECK'; state['blocked'] += 1
                    save('state.json', state)
                    if stop_on_safety_failure and error.code == 'CANDIDATE_BINDING_CHANGED':
                        state.update(stage='STOPPED', stop_reason=error.code); break
                    if stop_on_first_pair_failure and index == IDS[0]:
                        state.update(stage='STOPPED', stop_reason=error.code); break
                    continue
                request_id = str(uuid4())
                ledger.admit(request_id)
                direct = await generation(client, request_id, candidate['original'], label,
                    'DIRECT', row['before_receipt']['tokens'])
                if direct is None:
                    row['status'] = ('INCOMPLETE_PROVIDER_FAILURE' if continue_transport_failures
                                     else 'PROVIDER_UNAVAILABLE'); save('state.json', state)
                    if stop_on_first_pair_failure and index == IDS[0]:
                        state.update(stage='STOPPED', stop_reason='PROVIDER_UNAVAILABLE'); break
                    if breaker.open:
                        state['stop_reason'] = 'PROVIDER_CIRCUIT_OPEN'; break
                    continue
                row['direct'] = direct; row['status'] = 'DIRECT_PASSED'; save('state.json', state)
                # Rate scheduling is outside the timed optimization path.
                if pause:
                    await asyncio.sleep(max(0, pause - (perf_counter()-last_start)))
                opt_started = perf_counter()
                try:
                    outbound, preparation = await asyncio.to_thread(live_policy.prepare, index,
                        candidate['original'], candidate['transformed'], row['before_receipt'],
                        row['after_receipt'], supervisor)
                except calibration.Stop as error:
                    row['status'] = 'BLOCKED_OPTIMIZATION'; row['reason'] = error.code
                    state['blocked'] += 1
                    if error.code in ('QUALITY_INTEGRITY_FAIL', 'TOOL_INTEGRITY_FAIL'):
                        state['quality_fail'] += 1
                    if error.code == 'TOOL_INTEGRITY_FAIL': state['tool_integrity_incidents'] += 1
                    save('state.json', state)
                    if stop_on_safety_failure and error.code in ('QUALITY_INTEGRITY_FAIL',
                            'TOOL_INTEGRITY_FAIL', 'REQUEST_BODY_BINDING_FAIL'):
                        state.update(stage='STOPPED', stop_reason=error.code); break
                    if stop_on_first_pair_failure and index == IDS[0]:
                        state.update(stage='STOPPED', stop_reason=error.code); break
                    continue
                if preparation['strategy'] != 'DEDUPLICATE' or outbound != candidate['transformed']:
                    row['status'] = 'NO_OP'; state['no_ops'] += 1; save('state.json', state)
                    if stop_on_first_pair_failure and index == IDS[0]:
                        state.update(stage='STOPPED', stop_reason='NO_OP'); break
                    continue
                preparation.update(_before_native=candidate['original'],
                    _before_receipt=row['before_receipt'], _after_receipt=row['after_receipt'])
                optimized = await generation(client, request_id, outbound, label, 'SIRIUSX',
                    row['after_receipt']['tokens'], opt_started=opt_started, preparation=preparation)
                if optimized is None:
                    row['status'] = ('INCOMPLETE_PROVIDER_FAILURE' if continue_transport_failures
                                     else 'OPTIMIZED_PROVIDER_UNAVAILABLE'); save('state.json', state)
                    if stop_on_first_pair_failure and index == IDS[0]:
                        state.update(stage='STOPPED', stop_reason='PROVIDER_UNAVAILABLE'); break
                    if breaker.open: state['stop_reason'] = 'PROVIDER_CIRCUIT_OPEN'; break
                    continue
                public = {name: value for name, value in preparation.items() if not name.startswith('_')}
                row['optimized'] = {**optimized, **public, 'integrity_quality': preparation['quality'],
                    'cache_state': 'CACHE_INELIGIBLE', 'original_provider_tokens': row['before_receipt']['tokens'],
                    'transformed_provider_tokens': row['after_receipt']['tokens'],
                    'actual_tokens_removed': proof['actual_tokens_removed']}
                row['economics'] = mini_policy.pair_economics(direct, optimized,
                    row['before_receipt'], row['after_receipt'], preparation['optimization_ms'], candidate['original'])
                row['completed'] = True
                row['completed'] = beta.completed_pair(row) is not None
                row['status'] = 'MATCHED' if row['completed'] else 'BLOCKED_RESULT'
                if not row['completed']: state['blocked'] += 1
                save('state.json', state)
                if stop_on_safety_failure and not row['completed']:
                    state.update(stage='STOPPED', stop_reason='BLOCKED_RESULT'); break
                if stop_on_first_pair_failure and index == IDS[0] and not row['completed']:
                    state.update(stage='STOPPED', stop_reason='BLOCKED_RESULT'); break
                print(json.dumps(dict(pair=label, status=row['status'],
                    removed=proof['actual_tokens_removed'], optimization_ms=preparation['optimization_ms'])), flush=True)
        provisional = metrics(state['rows'], operations, state, ledger)
        if state['stage'] == 'RUNNING':
            state['stage'] = 'PASSED' if (transport is None and
            provisional['matched_pairs_completed'] >= minimum_matched_pairs and
            Decimal(provisional['verified_provider_input_saving_usd']) > 0 and
            Decimal(provisional['modeled_net_saving_usd']) > 0 and
            provisional['quality_fail'] == 0 and provisional['privacy_incidents'] == 0 and
            provisional['tool_integrity_incidents'] == 0 and provisional['secret_incidents'] == 0 and
            all(item['optimization_latency_ms'] <= 500 for item in provisional['completed_pair_metrics'])) else 'BLOCKED'
    except asyncio.CancelledError:
        state.update(stage='STOPPED', stop_reason='CLIENT_DISCONNECTED')
    except calibration.Stop as error:
        state.update(stage='STOPPED', stop_reason=error.code)
        if error.code == 'PROVIDER_SECRET_LEAKAGE': state['secret_incidents'] += 1
        if error.code == 'TOOL_INTEGRITY_FAIL': state['tool_integrity_incidents'] += 1
        if error.code == 'OUTPUT_QUALITY_FAIL': state['quality_fail'] += 1
    except BetaError as error:
        state.update(stage='STOPPED', stop_reason=error.code.value)
    except Exception:
        state.update(stage='STOPPED', stop_reason='LIVE_BETA_FAILED_CLOSED')
    finally:
        save('state.json', state)
        save('diagnostics.json', diagnostics)
        save('budget.json', dict(before=budget_before, after=ledger.snapshot()))
        summary = metrics(state['rows'], operations, state, ledger)
        write_report(summary)
    return summary


def hidden_key():
    if not sys.stdin.isatty():
        raise calibration.Stop('HIDDEN_INTERACTIVE_TERMINAL_REQUIRED')
    with warnings.catch_warnings():
        warnings.simplefilter('error', getpass.GetPassWarning)
        return getpass.getpass('Gemini live beta key (hidden): ')


def main():
    logging.disable(logging.CRITICAL)
    if sys.argv[1:] not in ([], ['--clipboard']):
        print('LIVE_BETA_STOPPED: INVALID_LAUNCH_ARGUMENT', flush=True)
        return 1
    calibration.guard()
    qualified_rows()
    if (RUN/'start.lock').exists() or (RUN/'state.json').exists():
        print('LIVE_BETA_ALREADY_STARTED: NO REPLAY', flush=True)
        return 1
    RUN.mkdir(exist_ok=True)
    descriptor = os.open(RUN/'start.lock', os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    os.close(descriptor)
    ledger = NativeSpendLedger(WORKSPACE/'outputs/siriusx-beta/run/spend.sqlite3', economics.LIMITS)
    supervisor = live_policy.LiveReadySupervisor()
    key = None
    try:
        calibration.admit_campaign(ledger, MAX_GENERATIONS*RESERVATION)
        supervisor.startup(warm_workers=2, timeout_seconds=15)
        if not supervisor.ready(): raise calibration.Stop('WORKER_NOT_READY')
        save('prompt-ready.json', dict(ready=True, pid=os.getpid(), model='gemini-3.8-flash',
            maximum_generations=12, tranche_subcap_usd=str(SUBCAP),
            worker_capacity_ready=True))
        print('LIVE OPTIMIZED BETA: six fixed workloads, at most 12 generations, no retries.', flush=True)
        print('Hidden Gemini key prompt ready. Shared $1 ledger and $0.22 tranche cap retained.', flush=True)
        key = qualification_run.read_clipboard_key() if sys.argv[1:] == ['--clipboard'] else hidden_key()
        if (not key or not key.isascii() or len(key) > 512 or any(char.isspace() for char in key)):
            raise calibration.Stop('KEY_INPUT_INVALID')
        result = asyncio.run(collect(key, ledger, supervisor))
        print(json.dumps({name: result[name] for name in ('stage', 'stop_reason',
            'matched_pairs_completed', 'provider_failures', 'generation_attempts')}), flush=True)
        if result['stage'] == 'PASSED':
            print('OPTIMIZED PRIVATE BETA: PASSED\nLIVE SAVINGS VERIFIED', flush=True)
        return 0 if result['stage'] == 'PASSED' else 1
    except Exception:
        print('LIVE_BETA_STOPPED: LOCAL_POLICY_OR_INPUT_FAILURE', flush=True)
        return 1
    finally:
        key = None
        supervisor.close()
        save('prompt-ready.json', dict(ready=False, pid=os.getpid(), model='gemini-3.8-flash'))


if __name__ == '__main__':
    raise SystemExit(main())
