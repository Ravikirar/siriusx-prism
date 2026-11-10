"""Single approved private experiment: <=6 generations, no retry/replay."""
import asyncio
from decimal import Decimal
from hashlib import sha256
import json
import logging
import os
from pathlib import Path
import re
from time import perf_counter
from uuid import uuid4

import httpx
from accounting import NativeSpendLedger, Operation
import calibration
import count_only
import economics_correction as e
import high_duplicate_cohort as h
import mini_policy as policy
import mini_worker
import native_protocol as p
import prism_gemini38_profile as profile
from siriusx_beta2 import fixtures as f
from siriusx_beta2.errors import BetaError
from mini_metadata import validate

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
COUNT = profile.BASE+':countTokens'
GENERATE = profile.BASE+':streamGenerateContent?alt=sse'
PAIRS = ((65, 'A'), (70, 'B'), (75, 'C'))
MAX_GENERATIONS = 6
MAX_OPERATIONS = 12


def save(name, metadata):
    validate(metadata)
    calibration.atomic(HERE/'run'/name, metadata)


def verify_preservation():
    # Prior evidence and frozen source are read-only; no regeneration of old reports.
    from build_report import preservation
    checks = preservation()
    pinned = json.loads((ROOT/'outputs/siriusx-beta2-final-preflight/EVIDENCE_MANIFEST.json').read_text())
    for name, expected in pinned.items():
        if sha256((ROOT/'outputs/siriusx-beta2-final-preflight'/name).read_bytes()).hexdigest() != expected:
            raise calibration.Stop('PREFLIGHT_EVIDENCE_CHANGED')
    state = json.loads((ROOT/'outputs/siriusx-beta2-final-preflight/status.json').read_text())
    if not state['preflight_ready'] or len(state['cases']) != 3 or not all(row['eligible'] for row in state['cases']):
        raise calibration.Stop('PREFLIGHT_NOT_READY')
    return checks


def guard():
    calibration.guard()


def campaign_budget(ledger):
    maximum = 6 * (Decimal(3300)*e.LIMITS.money('input_usd_per_million')+
                    Decimal(512)*e.LIMITS.money('output_usd_per_million'))/1000000
    calibration.admit_campaign(ledger, maximum)  # existing stricter admission headroom
    return maximum


def opaque_provider_id(response, key):
    for name in ('x-request-id', 'x-goog-request-id', 'request-id'):
        value = response.headers.get(name)
        if value is not None:
            if key in value:
                raise calibration.Stop('PROVIDER_SECRET_LEAKAGE')
            if re.fullmatch(r'[A-Za-z0-9_.:-]{1,160}', value):
                return value
    return None


async def observe(client, ledger, ident, native, key, operations, *, pair, route, expected,
                  source, opt_started=None, preparation=None, diagnostics=None):
    guard()
    endpoint = COUNT if route == 'COUNT' else GENERATE
    if len(operations) >= MAX_OPERATIONS or (route != 'COUNT' and sum(
            op['operation'] == Operation.GENERATION.value for op in operations) >= MAX_GENERATIONS):
        raise calibration.Stop('CAMPAIGN_CALL_LIMIT')
    if profile.cache_mechanism(native):
        raise calibration.Stop('CACHE_REFERENCE_PRESENT')
    reserved = ledger.reserve_native(ident, endpoint, 3300)
    operation = dict(pair=pair, route=route, model=profile.MODEL,
        operation=Operation.COUNT.value if route == 'COUNT' else Operation.GENERATION.value,
        request_id=ident, reserved_usd=str(reserved), http_status=None,
        body_sha256=sha256(p.encode(native)).hexdigest(), body_bytes=len(p.encode(native)),
        attempted=False, completed=False, error=None)
    operations.append(operation)
    save('operations.json', operations)
    body = ({'generateContentRequest': {'model': 'models/'+profile.MODEL, **native}}
            if route == 'COUNT' else native)
    request = client.build_request('POST', endpoint, content=p.encode(body),
        headers={'x-goog-api-key': key, 'content-type': 'application/json'})
    response, data, parser = None, bytearray(), p.SSE() if route != 'COUNT' else None
    started, ttft, phase = perf_counter(), None, 'RESPONSE_HEADERS'
    def note(error):
        if diagnostics is not None and operation['attempted']:
            try:
                from provider_diagnostics import record
                diagnostics.append(record(error, phase=phase, started=started,
                    http_status=operation['http_status'],
                    provider_request_id=operation.get('provider_request_id')))
            except Exception:
                diagnostics.append(dict(failure_classification='TRANSPORT_FAILURE',
                    failure_stage='UNKNOWN', exception_type='UnknownException',
                    exception_message='Unclassified transport error',
                    elapsed_ms=(perf_counter()-started)*1000, os_socket_error_code=None,
                    http_status=operation['http_status'], provider_request_id=None))
    try:
        guard()
        if opt_started is not None:
            elapsed = (perf_counter()-opt_started)*1000
            preparation['optimization_ms'] = elapsed
            operation['optimization_ms'] = elapsed
            if elapsed > 500:
                raise calibration.Stop('LATENCY_GATE_FAIL')
            revised = policy.proof(preparation['_before_native'], native,
                preparation['_before_receipt'], preparation['_after_receipt'], elapsed)
            if preparation['strategy'] == 'DEDUPLICATE' and not revised.get('eligible'):
                raise calibration.Stop('FINAL_ECONOMIC_GATE_FAIL')
            # Final actual repricing and current routing check are in elapsed time.
            guard()
            elapsed = (perf_counter()-opt_started)*1000
            preparation['optimization_ms'] = elapsed
            operation['optimization_ms'] = elapsed
            if elapsed > 500:
                raise calibration.Stop('LATENCY_GATE_FAIL')
        started = perf_counter()  # upstream observation starts after all local admission work
        if opt_started is not None:
            preparation['optimization_ms'] = (started-opt_started)*1000
            operation['optimization_ms'] = preparation['optimization_ms']
            if preparation['optimization_ms'] > 500:
                raise calibration.Stop('LATENCY_GATE_FAIL')
        operation['attempted'] = True
        async with asyncio.timeout(30):
            response = await client.send(request, stream=True)
            operation['http_status'] = response.status_code
            if any(key in value for value in response.headers.values()):
                raise calibration.Stop('PROVIDER_SECRET_LEAKAGE')
            operation['provider_request_id'] = opaque_provider_id(response, key)
            if response.status_code != 200:
                raise calibration.Stop('PROVIDER_HTTP_ERROR')
            phase = 'RESPONSE_BODY'
            async for chunk in response.aiter_bytes():
                data.extend(chunk)
                if len(data) > (4096 if route == 'COUNT' else 65536):
                    raise calibration.Stop('PROVIDER_RESPONSE_LIMIT')
                if key.encode() in data:
                    raise calibration.Stop('PROVIDER_SECRET_LEAKAGE')
                if parser is not None:
                    parser.feed(chunk)
                    if ttft is None and parser.text:
                        ttft = (perf_counter()-started)*1000
            if route == 'COUNT':
                value = json.loads(data)
                tokens = p.integer(value['totalTokens'], zero=False)
                if type(value.get('cachedContentTokenCount', 0)) is not int or value.get('cachedContentTokenCount', 0) != 0:
                    raise calibration.Stop('CACHE_EVIDENCE_CONFLICT')
                operation['provider_tokens'] = tokens
                result = count_only.record_receipt(native, tokens, source)
            else:
                phase = 'CLIENT_PROTOCOL'
                parser.finish()
                counts, model = parser.counts, parser.model
                operation.update(usage=counts, returned_model=model)
                if counts['promptTokenCount'] != expected:
                    raise calibration.Stop('INPUT_ACCOUNTING_MISMATCH')
                if counts['cachedContentTokenCount'] not in (None, 0):
                    raise calibration.Stop('CACHE_EVIDENCE_CONFLICT')
                if counts['candidatesTokenCount']+(counts['thoughtsTokenCount'] or 0) > 512:
                    raise calibration.Stop('OUTPUT_CAP_EXCEEDED')
                if not f.output_quality(parser.text):
                    operation['quality'] = 'FAIL'
                    raise calibration.Stop('OUTPUT_QUALITY_FAIL')
                result = dict(model=model, usage=counts, quality='PASS', http_status=200,
                    ttft_ms=ttft, latency_ms=(perf_counter()-started)*1000,
                    provider_request_id=operation.get('provider_request_id'), streaming='PASS')
                operation.update(usage=counts, returned_model=model, quality='PASS', ttft_ms=ttft)
            operation['completed'] = True
            return result
    except asyncio.CancelledError:
        operation['error'] = 'CLIENT_DISCONNECTED'
        raise
    except (httpx.TimeoutException, TimeoutError) as error:
        note(error)
        operation['error'] = 'PROVIDER_TIMEOUT'
        raise calibration.Stop('PROVIDER_TIMEOUT') from None
    except calibration.Stop as error:
        if error.code == 'PROVIDER_HTTP_ERROR':
            note(error)
        operation['error'] = error.code
        raise
    except Exception as error:
        note(error)
        operation['error'] = 'PROVIDER_PROTOCOL_ERROR'
        raise calibration.Stop('PROVIDER_PROTOCOL_ERROR') from None
    finally:
        operation['latency_ms'] = (perf_counter()-started)*1000
        request.headers.pop('x-goog-api-key', None)
        client.cookies.clear()
        data.clear()
        if parser is not None:
            parser.text, parser.buffer, parser.lines = '', bytearray(), []
        save('operations.json', operations)
        if response is not None:
            try:
                await asyncio.wait_for(response.aclose(), 1)
            except Exception:
                pass


async def collect(key, ledger, supervisor, *, transport=None, pause=15):
    source = 'LIVE_GEMINI_COUNT_TOKENS' if transport is None else 'TEST_DATA'
    state = dict(stage='RUNNING', source=source, pairs=[], admissions=[], stop_reason=None,
        maximum_generation_calls=6, maximum_operations=12, automatic_retries=0,
        global_optimization_enabled=False, cache_economics='UNVERIFIED',
        privacy_incidents=0, secret_incidents=0, tool_integrity_incidents=0)
    operations, last_start = [], None
    budget_before = ledger.snapshot()
    save('state.json', state)
    async def slot():
        nonlocal last_start
        if last_start is not None:
            await asyncio.sleep(max(0, pause-(perf_counter()-last_start)))
        last_start = perf_counter()
    try:
        async with httpx.AsyncClient(transport=transport, timeout=30, trust_env=False,
                follow_redirects=False) as client:
            for nominal, pair in PAIRS:
                guard()
                original = mini_worker.original(nominal)
                before_native, candidate_native = h.native(original), h.native(f.distinct(original))
                ident = str(uuid4()); ledger.admit(ident)
                await slot()
                before = await observe(client, ledger, ident, before_native, key, operations,
                    pair=pair, route='COUNT', expected=None, source=source)
                # Fresh ORIGINAL evidence must pass before any generation.
                if not 0 < before['tokens'] <= 3300 or before['tokens'] >= 4096:
                    state['admissions'].append(dict(pair=pair, accepted=False,
                        original_tokens=before['tokens'], reason='ORIGINAL_CACHE_MARGIN_FAIL'))
                    save('state.json', state)
                    continue
                await slot()
                after = await observe(client, ledger, ident, candidate_native, key, operations,
                    pair=pair, route='COUNT', expected=None, source=source)
                admission = policy.proof(before_native, candidate_native, before, after)
                state['admissions'].append(dict(pair=pair, nominal_density=nominal,
                    constructed_density=mini_worker.DENSITIES[nominal], **admission))
                save('state.json', state)
                if not admission.get('eligible'):
                    continue
                await slot()
                direct = await observe(client, ledger, ident, before_native, key, operations,
                    pair=pair, route='DIRECT', expected=before['tokens'], source=source)
                row = dict(pair=pair, nominal_density=nominal, constructed_density=mini_worker.DENSITIES[nominal],
                    before_receipt=before, after_receipt=after, direct=direct, optimized=None,
                    economics=None, completed=False)
                state['pairs'].append(row); save('state.json', state)
                await slot()  # Rate scheduling is before optimizer admission, never inside the timed path.
                opt_started = perf_counter()
                try:
                    outbound, preparation = await asyncio.to_thread(policy.prepare, nominal,
                        before_native, candidate_native, before, after, supervisor)
                except calibration.Stop as error:
                    row['optimized'] = dict(strategy='NO_OP', reason=error.code, quality='UNKNOWN',
                        fallback_action='NONE', optimization_ms=(perf_counter()-opt_started)*1000,
                        dispatched=False)
                    save('state.json', state)
                    raise
                preparation.update(_before_native=before_native, _before_receipt=before, _after_receipt=after)
                expected = after['tokens'] if preparation['strategy'] == 'DEDUPLICATE' else before['tokens']
                optimized = await observe(client, ledger, ident, outbound, key, operations,
                    pair=pair, route='SIRIUSX', expected=expected, source=source,
                    opt_started=opt_started, preparation=preparation)
                public_preparation = {name: value for name, value in preparation.items() if not name.startswith('_')}
                row['optimized'] = {**optimized, **public_preparation,
                    'integrity_quality': preparation['quality'], 'quality': optimized['quality'],
                    'cache_state': 'CACHE_INELIGIBLE', 'cache_reason': 'BELOW_DOCUMENTED_CACHE_MINIMUM',
                    'original_provider_tokens': before['tokens'], 'transformed_provider_tokens': expected,
                    'actual_tokens_removed': before['tokens']-expected,
                    'actual_reduction_percent': str(Decimal(before['tokens']-expected)/before['tokens']*100)}
                if preparation['strategy'] == 'DEDUPLICATE':
                    row['economics'] = policy.pair_economics(direct, optimized, before, after,
                        preparation['optimization_ms'], before_native)
                row['completed'] = True; save('state.json', state)
                print(json.dumps(dict(pair=pair, strategy=preparation['strategy'],
                    removed=before['tokens']-expected, optimization_ms=preparation['optimization_ms'],
                    quality='PASS')), flush=True)
            passed = (len(state['pairs']) == 3 and all(row['completed'] and row['optimized']['strategy'] == 'DEDUPLICATE'
                and row['optimized']['optimization_ms'] <= 500 and row['economics']['accepted'] for row in state['pairs']))
            state['stage'] = 'PASSED' if passed and source == 'LIVE_GEMINI_COUNT_TOKENS' else 'NOT_PASSED'
    except asyncio.CancelledError:
        state.update(stage='STOPPED', stop_reason='CLIENT_DISCONNECTED')
    except calibration.Stop as error:
        state.update(stage='STOPPED', stop_reason=error.code)
        if error.code == 'PROVIDER_SECRET_LEAKAGE':
            state['secret_incidents'] += 1
        if error.code == 'TOOL_INTEGRITY_FAIL':
            state['tool_integrity_incidents'] += 1
    except BetaError as error:
        state.update(stage='STOPPED', stop_reason=error.code.value)
    except Exception:
        state.update(stage='STOPPED', stop_reason='MINI_TRANCHE_FAILED_CLOSED')
    finally:
        state['generation_calls_attempted'] = sum(op['operation'] == Operation.GENERATION.value and op['attempted'] for op in operations)
        state['generation_calls_completed'] = sum(op['operation'] == Operation.GENERATION.value and op['completed'] for op in operations)
        state['provider_operations'] = len(operations)
        state['worker_stats'] = supervisor.stats()
        save('state.json', state)
        save('budget.json', dict(before=budget_before, after=ledger.snapshot()))
    return state


def main():
    logging.disable(logging.CRITICAL)
    run = HERE/'run'; run.mkdir(exist_ok=True)
    if (run/'state.json').exists():
        print('MINI_TRANCHE_ALREADY_STARTED: NO REPLAY')
        return 1
    key, supervisor = None, policy.ReadyOnlySupervisor()
    lock = run/'mini.lock'
    try:
        guard(); verify_preservation()
        descriptor = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600); os.close(descriptor)
        ledger = NativeSpendLedger(ROOT/'outputs/siriusx-beta/run/spend.sqlite3', e.LIMITS)
        maximum = campaign_budget(ledger)
        # Bounded empty-worker preparation BEFORE key entry / request admission.
        supervisor.startup(warm_workers=2, timeout_seconds=15)
        save('prompt-ready.json', dict(ready=True, pid=os.getpid(), maximum_generations=6,
            maximum_new_reservation_usd=str(maximum), worker_capacity_ready=supervisor.ready()))
        print('Approved PRIVATE mini-tranche: <=6 generations; existing $1 ledger; no retries.', flush=True)
        print('Only fixed public synthetic exact dedupe; READY-only supervised workers; 500 ms limit.', flush=True)
        key = count_only.read_hidden_key()
        if not key or not key.isascii() or len(key) > 512 or any(char.isspace() for char in key):
            raise calibration.Stop('KEY_INPUT_INVALID')
        result = asyncio.run(collect(key, ledger, supervisor))
        print(json.dumps({name: result[name] for name in ('stage', 'stop_reason', 'generation_calls_attempted', 'generation_calls_completed')}))
        return 0 if result['stage'] == 'PASSED' else 1
    except (Exception, KeyboardInterrupt):
        print('MINI_TRANCHE_STOPPED: LOCAL_POLICY_OR_INPUT_FAILURE')
        return 1
    finally:
        key = None
        supervisor.close()
        save('prompt-ready.json', dict(ready=False, pid=os.getpid()))
        if lock.exists():
            lock.unlink()
