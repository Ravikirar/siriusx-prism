"""Operator-started, one-use continuation; no automatic retries or policy changes."""
import asyncio
from decimal import Decimal
from hashlib import sha256
import json
import logging
import os
from pathlib import Path
from time import perf_counter, time
from uuid import uuid4

import httpx
from accounting import NativeSpendLedger, Operation
import calibration
import count_only
import economics_correction as e
import high_duplicate_cohort as h
import mini_metadata
import mini_policy as policy
import mini_run as base
import mini_worker
from siriusx_beta2 import fixtures as f
from siriusx_beta2.errors import BetaError

HERE = Path(__file__).resolve().parent
ORIGINAL = HERE.parent/'siriusx-optimized-mini-tranche'
MAX_ATTEMPTS, MAX_COMPLETED = 7, 6
MAX_NEW_OPERATIONS = 18  # Twelve fresh counts plus six generations.
COOLDOWN_SECONDS = 30

# This is a separate staging schema, never a change to frozen telemetry/policy.
mini_metadata.LABELS.update({'PROVIDER_TRANSIENT_503', 'RESUME_CHECKPOINT_INVALID',
    'RESUME_CHECKPOINT_CHANGED', 'RESUME_CALL_LIMIT', 'DIRECT_RECOUNT_MISMATCH',
    'OPTIMIZATION_GATE_NOT_PASSED', 'RESUME_FAILED_CLOSED'})


def save(name, metadata):
    mini_metadata.validate(metadata)
    calibration.atomic(HERE/'run'/name, metadata)


def verify_checkpoint(*, cooldown=False):
    pinned = json.loads((HERE/'ORIGINAL_EVIDENCE_SHA256.json').read_text())
    for name, expected in pinned.items():
        if sha256((ORIGINAL/name).read_bytes()).hexdigest() != expected:
            raise calibration.Stop('RESUME_CHECKPOINT_CHANGED')
    state = json.loads((ORIGINAL/'run/state.json').read_text())
    ops = json.loads((ORIGINAL/'run/operations.json').read_text())
    generations = [op for op in ops if op['operation'] == Operation.GENERATION.value]
    if not (state['stage'] == 'STOPPED' and state['generation_calls_attempted'] == 1
            and state['generation_calls_completed'] == 0 and len(generations) == 1
            and generations[0]['pair'] == 'A' and generations[0]['route'] == 'DIRECT'
            and generations[0]['attempted'] and not generations[0]['completed']
            and generations[0]['http_status'] == 503):
        raise calibration.Stop('RESUME_CHECKPOINT_INVALID')
    if cooldown and time()-(ORIGINAL/'run/operations.json').stat().st_mtime < COOLDOWN_SECONDS:
        raise calibration.Stop('RESUME_CHECKPOINT_INVALID')
    return ops


def counts(operations):
    gens = [op for op in operations if op['operation'] == Operation.GENERATION.value]
    return sum(bool(op['attempted']) for op in gens), sum(bool(op['completed']) for op in gens)


def check_limits(prior, operations, *, generation):
    attempted, completed = counts(prior+operations)
    # Conservatively also count reserved-but-not-dispatched generation intents.
    intents = sum(op['operation'] == Operation.GENERATION.value for op in prior+operations)
    if (len(operations) >= MAX_NEW_OPERATIONS or
            generation and (attempted >= MAX_ATTEMPTS or intents >= MAX_ATTEMPTS or completed >= MAX_COMPLETED)):
        raise calibration.Stop('RESUME_CALL_LIMIT')


async def collect(key, ledger, supervisor, *, transport=None, pause=15):
    prior = verify_checkpoint()
    # Reuse the exact observer/parser/reservation implementation in a NEW journal.
    # No source file or frozen limit is changed; these are experiment call caps.
    base.HERE, base.MAX_OPERATIONS = HERE, MAX_NEW_OPERATIONS
    state = dict(stage='RUNNING', source='LIVE_GEMINI_COUNT_TOKENS' if transport is None else 'TEST_DATA',
        pairs=[], admissions=[], stop_reason=None, maximum_generation_calls=MAX_ATTEMPTS,
        maximum_operations=MAX_NEW_OPERATIONS, automatic_retries=0, global_optimization_enabled=False,
        cache_economics='UNVERIFIED', privacy_incidents=0, secret_incidents=0, tool_integrity_incidents=0)
    operations, last_start = [], None
    budget_before = ledger.snapshot()
    save('state.json', state)

    async def observe(client, ident, native, pair, route, expected=None, **kwargs):
        nonlocal last_start
        check_limits(prior, operations, generation=route != 'COUNT')
        if last_start is not None:
            await asyncio.sleep(max(0, pause-(perf_counter()-last_start)))
        last_start = perf_counter()
        # Scheduling happens before the complete optimization timing starts.
        return await base.observe(client, ledger, ident, native, key, operations, pair=pair,
            route=route, expected=expected, source=state['source'], **kwargs)

    async def fresh(client, ident, pair, before_native, candidate_native):
        before = await observe(client, ident, before_native, pair, 'COUNT')
        if not 0 < before['tokens'] <= 3300 or before['tokens'] >= 4096:
            raise calibration.Stop('ORIGINAL_CACHE_MARGIN_FAIL')
        after = await observe(client, ident, candidate_native, pair, 'COUNT')
        proof = policy.proof(before_native, candidate_native, before, after)
        if not proof.get('eligible'):
            raise calibration.Stop('OPTIMIZATION_GATE_NOT_PASSED')
        return before, after, proof

    try:
        async with httpx.AsyncClient(transport=transport, timeout=30, trust_env=False, follow_redirects=False) as client:
            for nominal, pair in base.PAIRS:
                base.guard()
                original = mini_worker.original(nominal)
                before_native, candidate_native = h.native(original), h.native(f.distinct(original))
                ident = str(uuid4()); ledger.admit(ident)
                before, after, proof = await fresh(client, ident, pair, before_native, candidate_native)
                state['admissions'].append(dict(pair=pair, nominal_density=nominal,
                    constructed_density=mini_worker.DENSITIES[nominal], **proof))
                save('state.json', state)
                direct = await observe(client, ident, before_native, pair, 'DIRECT', before['tokens'])
                row = dict(pair=pair, nominal_density=nominal, constructed_density=mini_worker.DENSITIES[nominal],
                    before_receipt=before, after_receipt=after, direct=direct, optimized=None, economics=None, completed=False)
                state['pairs'].append(row); save('state.json', state)
                # Recheck native counts AFTER the successful DIRECT, before any optimized dispatch.
                checked_before, checked_after, proof = await fresh(client, ident, pair, before_native, candidate_native)
                if checked_before['tokens'] != direct['usage']['promptTokenCount']:
                    raise calibration.Stop('DIRECT_RECOUNT_MISMATCH')
                before, after = checked_before, checked_after
                row.update(before_receipt=before, after_receipt=after); save('state.json', state)
                check_limits(prior, operations, generation=True)
                # Same unchanged 4/min schedule, outside the 500 ms optimizer path.
                if last_start is not None:
                    await asyncio.sleep(max(0, pause-(perf_counter()-last_start)))
                last_start = perf_counter()
                opt_started = perf_counter()
                outbound, preparation = await asyncio.to_thread(policy.prepare, nominal,
                    before_native, candidate_native, before, after, supervisor)
                public = {name:value for name,value in preparation.items() if not name.startswith('_')}
                row['optimized'] = dict(**public, dispatched=False); save('state.json', state)
                # No live NO_OP substitute: a failed optimization gate stops this sequence.
                if preparation['strategy'] != 'DEDUPLICATE':
                    raise calibration.Stop('OPTIMIZATION_GATE_NOT_PASSED')
                preparation.update(_before_native=before_native, _before_receipt=before, _after_receipt=after)
                optimized = await base.observe(client, ledger, ident, outbound, key, operations,
                    pair=pair, route='SIRIUSX', expected=after['tokens'], source=state['source'],
                    opt_started=opt_started, preparation=preparation)
                public = {name:value for name,value in preparation.items() if not name.startswith('_')}
                removed = before['tokens']-after['tokens']
                row['optimized'] = {**optimized, **public, 'dispatched':True, 'integrity_quality':preparation['quality'],
                    'quality':optimized['quality'], 'cache_state':'CACHE_INELIGIBLE',
                    'cache_reason':'BELOW_DOCUMENTED_CACHE_MINIMUM', 'original_provider_tokens':before['tokens'],
                    'transformed_provider_tokens':after['tokens'], 'actual_tokens_removed':removed,
                    'actual_reduction_percent':str(Decimal(removed)/before['tokens']*100)}
                save('state.json', state)
                row['economics'] = policy.pair_economics(direct, optimized, before, after,
                    preparation['optimization_ms'], before_native)
                row['completed'] = True; save('state.json', state)
                print(json.dumps(dict(pair=pair, strategy='DEDUPLICATE', removed=removed,
                    optimization_ms=preparation['optimization_ms'], quality='PASS')), flush=True)
            passed = len(state['pairs']) == 3 and all(row['completed'] and row['economics']['accepted']
                and row['optimized']['optimization_ms'] <= 500 for row in state['pairs'])
            state['stage'] = 'PASSED' if passed and transport is None else 'NOT_PASSED'
    except asyncio.CancelledError:
        state.update(stage='STOPPED', stop_reason='CLIENT_DISCONNECTED')
    except calibration.Stop as error:
        classification = error.code
        if error.code == 'PROVIDER_HTTP_ERROR' and operations and operations[-1].get('http_status') == 503:
            classification = 'PROVIDER_TRANSIENT_503'
        state.update(stage='STOPPED', stop_reason=classification)
        if error.code == 'PROVIDER_SECRET_LEAKAGE': state['secret_incidents'] += 1
        if error.code == 'TOOL_INTEGRITY_FAIL': state['tool_integrity_incidents'] += 1
    except BetaError as error:
        state.update(stage='STOPPED', stop_reason=error.code.value)
    except Exception:
        state.update(stage='STOPPED', stop_reason='RESUME_FAILED_CLOSED')
    finally:
        attempted, completed = counts(operations)
        state.update(generation_calls_attempted=attempted, generation_calls_completed=completed,
            provider_operations=len(operations), worker_stats=supervisor.stats())
        save('state.json', state)
        save('budget.json', dict(before=budget_before, after=ledger.snapshot()))
    return state


def main():
    logging.disable(logging.CRITICAL)
    run = HERE/'run'; run.mkdir(exist_ok=True)
    if (run/'state.json').exists() or (run/'manual-start.lock').exists():
        print('MANUAL_CONTINUATION_ALREADY_STARTED: NO REPLAY'); return 1
    key, supervisor = None, policy.ReadyOnlySupervisor()
    started = False
    try:
        base.guard(); base.verify_preservation(); verify_checkpoint(cooldown=True)
        # Durable one-use tombstone survives failure/crash; NEVER delete it to retry.
        descriptor = os.open(run/'manual-start.lock', os.O_CREAT|os.O_EXCL|os.O_WRONLY, 0o600)
        os.close(descriptor); started = True
        ledger = NativeSpendLedger(base.ROOT/'outputs/siriusx-beta/run/spend.sqlite3', e.LIMITS)
        maximum = base.campaign_budget(ledger)
        supervisor.startup(warm_workers=2, timeout_seconds=15)
        save('prompt-ready.json', dict(ready=True, pid=os.getpid(), maximum_generations=7,
            maximum_new_reservation_usd=str(maximum), worker_capacity_ready=supervisor.ready()))
        print('Operator-started continuation: original 503 preserved; combined maximum 7 attempts / 6 completions.', flush=True)
        print('Existing $1 ledger; no retries. Hidden local key entry starts ONE replacement DIRECT baseline.', flush=True)
        key = count_only.read_hidden_key()
        if not key or not key.isascii() or len(key) > 512 or any(char.isspace() for char in key):
            raise calibration.Stop('KEY_INPUT_INVALID')
        result = asyncio.run(collect(key, ledger, supervisor))
        from resume_report import main as report
        report()
        return 0 if result['stage'] == 'PASSED' else 1
    except (Exception, KeyboardInterrupt):
        print('MANUAL_CONTINUATION_STOPPED: LOCAL_POLICY_OR_INPUT_FAILURE'); return 1
    finally:
        key = None; supervisor.close()
        if started: save('prompt-ready.json', dict(ready=False, pid=os.getpid()))


if __name__ == '__main__':
    raise SystemExit(main())
