"""One-use, operator-keyed Gemini count-only qualification. No generations."""

import asyncio
from collections import deque
from hashlib import sha256
import json
import logging
import os
from pathlib import Path
import subprocess
import sys
from time import monotonic, perf_counter
from uuid import uuid4

import httpx

HERE = Path(__file__).resolve().parent
OUT = HERE.parent
WORKSPACE = OUT.parent
for folder in ('siriusx-beta2-final-preflight', 'siriusx-beta2-gemini38-profile',
               'siriusx-beta2-gemini38-economics-correction', 'siriusx-optimized-mini-tranche',
               'siriusx-beta2-integrity-remediation', 'siriusx-beta2', 'siriusx'):
    sys.path.insert(0, str(OUT/folder))

import beta_tranche as beta
import calibration
import count_only
import high_duplicate_cohort as cohort
import mini_policy
import native_protocol as protocol
import prism_gemini38_profile as profile
from accounting import NativeSpendLedger

RUN = HERE/'run'
COUNT_ENDPOINT = profile.BASE + ':countTokens'
MAX_COUNT_OPERATIONS = 24
CONCURRENT_LIMIT = 4
COUNT_TIMEOUT_SECONDS = 30  # unchanged observation timeout
PACING_SECONDS = 60.5  # four starts in every rolling minute
ESTIMATED_OPTIMIZATION_MS = 376.3  # retained worst large-cohort P95, below unchanged 500 ms


class Stop(Exception):
    def __init__(self, code):
        self.code = code
        super().__init__(code)


def save(name, value):
    # Only allow our fixed metadata journals. Never accept request/response body.
    if name not in {'qualification-state.json', 'count-operations.json', 'prompt-ready.json'}:
        raise Stop('JOURNAL_NAME_INVALID')
    calibration.atomic(RUN/name, value)


def preselection():
    value = json.loads((RUN/'preselection.json').read_text(encoding='utf-8'))
    if (value.get('initial') != list(range(1, 7)) or
            value.get('fallback_in_order') != list(range(7, 13)) or
            value.get('maximum_checked_candidates') != 12 or
            value.get('target_qualified') != 6 or
            value.get('maximum_concurrent_count_requests') != 4 or
            value.get('maximum_count_requests_per_rolling_minute') != 4 or
            value.get('generation_calls_authorized') != 0 or
            value.get('automatic_retries') != 0 or value.get('model') != profile.MODEL or
            value.get('candidate_manifest_sha256') != sha256(
                (HERE/'candidate_manifest.json').read_bytes()).hexdigest()):
        raise Stop('PRESELECTION_INVALID')
    return value


def read_clipboard_key():
    """One-time operator-approved Windows clipboard handoff, then clear it."""
    try:
        copied = subprocess.run(['powershell.exe', '-NoProfile', '-Command', 'Get-Clipboard -Raw'],
                                capture_output=True, text=True, timeout=8, check=False)
        cleared = subprocess.run(['powershell.exe', '-NoProfile', '-Command',
                                  "Set-Clipboard -Value ' '"],
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                 timeout=8, check=False)
    except Exception:
        raise Stop('CLIPBOARD_HANDOFF_FAILED') from None
    if copied.returncode != 0 or cleared.returncode != 0:
        raise Stop('CLIPBOARD_HANDOFF_FAILED')
    value = copied.stdout.rstrip('\r\n')
    if (not value.startswith('AQ.') or not value.isascii() or
            not 40 <= len(value) <= 512 or any(char.isspace() for char in value)):
        raise Stop('CLIPBOARD_KEY_INVALID')
    return value


def prepared(index):
    ratio, style, original = beta.candidate(index, cohort)
    transformed, integrity = cohort.transform(original)
    if integrity['quality'] != 'PASS' or integrity['transform_wall_ms'] > 500:
        raise Stop('INTEGRITY_OR_LATENCY_FAIL')
    before, after = cohort.native(original), cohort.native(transformed)
    pinned = json.loads((HERE/'candidate_manifest.json').read_text(encoding='utf-8'))[index-1]
    if (pinned['id'] != f'SYN-{index:02d}' or
            pinned['original_body_sha256'] != sha256(protocol.encode(before)).hexdigest() or
            pinned['transformed_body_sha256'] != sha256(protocol.encode(after)).hexdigest()):
        raise Stop('CANDIDATE_BINDING_CHANGED')
    if profile.cache_mechanism(before) or profile.cache_mechanism(after):
        raise Stop('CACHE_REFERENCE_PRESENT')
    return dict(index=index, id=f'SYN-{index:02d}', ratio=ratio, style=style,
                original=before, transformed=after, quality=integrity['quality'])


class RateGate:
    """Four count starts per rolling 60 seconds; batches can be concurrent."""

    def __init__(self, clock=monotonic, sleep=asyncio.sleep):
        self.clock, self.sleep = clock, sleep
        self.starts = deque()

    async def slots(self, amount):
        if type(amount) is not int or not 1 <= amount <= CONCURRENT_LIMIT:
            raise Stop('COUNT_CONCURRENCY_LIMIT')
        while True:
            now = self.clock()
            while self.starts and now - self.starts[0] >= PACING_SECONDS:
                self.starts.popleft()
            if len(self.starts) + amount <= CONCURRENT_LIMIT:
                self.starts.extend([now] * amount)
                return
            await self.sleep(max(.01, PACING_SECONDS - (now - self.starts[0])))


async def count_one(client, ledger, key, candidate, representation, request_id,
                    state, operations, breaker, *, source):
    if breaker.open or len(operations) >= MAX_COUNT_OPERATIONS:
        raise Stop('COUNT_OPERATION_LIMIT_OR_BREAKER')
    native = candidate['original' if representation == 'ORIGINAL' else 'transformed']
    calibration.guard()
    if profile.cache_mechanism(native):
        raise Stop('CACHE_REFERENCE_PRESENT')
    digest = sha256(protocol.encode(native)).hexdigest()
    operation = dict(candidate=candidate['id'], representation=representation,
                     endpoint_operation='models.countTokens', model=profile.MODEL,
                     body_sha256=digest, body_bytes=len(protocol.encode(native)),
                     reserved_usd='0', attempted=False, completed=False,
                     http_status=None, provider_tokens=None, error=None)
    # Admission and reservation are from the SAME retained $1 shared ledger.
    ledger.reserve_native(request_id, COUNT_ENDPOINT, 3300)
    operations.append(operation)
    save('count-operations.json', operations)
    body = protocol.encode({'generateContentRequest': {'model': 'models/'+profile.MODEL, **native}})
    request = client.build_request('POST', COUNT_ENDPOINT, content=body,
                                   headers={'x-goog-api-key': key, 'content-type': 'application/json'})
    response, data = None, bytearray()
    started = perf_counter()
    try:
        calibration.guard()
        if breaker.open:
            operation['error'] = 'PROVIDER_CIRCUIT_OPEN'
            return None
        operation['attempted'] = True
        async with asyncio.timeout(COUNT_TIMEOUT_SECONDS):
            response = await client.send(request, stream=True)
            operation['http_status'] = response.status_code
            # Provider error bodies and headers are never read into metadata.
            if response.status_code != 200:
                operation['error'] = ('PROVIDER_UNAVAILABLE' if beta.provider_unavailable(response.status_code)
                                      else 'PROVIDER_HTTP_ERROR')
                return None
            async for chunk in response.aiter_bytes():
                data.extend(chunk)
                if len(data) > 4096:
                    raise Stop('PROVIDER_COUNT_RESPONSE_LIMIT')
            value = json.loads(data)
            tokens = protocol.integer(value['totalTokens'], zero=False)
            if (type(value.get('cachedContentTokenCount', 0)) is not int or
                    value.get('cachedContentTokenCount', 0) != 0):
                raise Stop('CACHE_EVIDENCE_CONFLICT')
            operation.update(completed=True, provider_tokens=tokens)
            return count_only.record_receipt(native, tokens, source)
    except (httpx.TimeoutException, TimeoutError):
        operation['error'] = 'PROVIDER_COUNT_TIMEOUT'
        return None
    except Stop as error:
        operation['error'] = error.code
        return None
    except Exception:
        operation['error'] = 'PROVIDER_COUNT_PROTOCOL_ERROR'
        return None
    finally:
        operation['wall_clock_latency_ms'] = (perf_counter()-started)*1000
        request.headers.pop('x-goog-api-key', None)
        client.cookies.clear()
        data.clear()
        if response is not None:
            try:
                await asyncio.wait_for(response.aclose(), 1)
            except Exception:
                pass
        save('count-operations.json', operations)


async def measure_batch(client, ledger, key, jobs, state, operations, breaker,
                        rate, *, source):
    if breaker.open or len(jobs) > CONCURRENT_LIMIT:
        raise Stop('PROVIDER_CIRCUIT_OPEN')
    if rate is not None:
        await rate.slots(len(jobs))
    calibration.guard()
    # Each job is one exact representation; all start together, max four.
    results = await asyncio.gather(*(count_one(client, ledger, key, candidate, representation,
                                                request_id, state, operations, breaker, source=source)
                                     for candidate, representation, request_id in jobs))
    latest = operations[-len(jobs):]
    for operation in latest:
        status = operation['http_status']
        if type(status) is int:
            breaker.record(status)
        if breaker.open:
            state['stop_reason'] = 'PROVIDER_CIRCUIT_OPEN'
    state['provider_failures'] = sum(beta.provider_unavailable(op['http_status']) for op in operations)
    state['count_operations'] = sum(op['attempted'] for op in operations)
    save('qualification-state.json', state)
    if breaker.open:
        raise Stop('PROVIDER_CIRCUIT_OPEN')
    if any(op['error'] not in (None, 'PROVIDER_UNAVAILABLE') for op in latest):
        raise Stop('COUNT_OPERATION_FAILED')
    return results


def settle(candidate, before, after, supervisor, state, *, source):
    if not supervisor.ready():
        raise Stop('WORKER_NOT_READY')
    result = beta.qualify_exact(candidate['original'], candidate['transformed'], before, after,
                                count_only, quality=candidate['quality'],
                                capacity_ready=supervisor.ready(),
                                added_ms=ESTIMATED_OPTIMIZATION_MS)
    row = dict(candidate=candidate['id'], duplicate_target_percent=candidate['ratio'],
               style=candidate['style'], original_body_sha256=sha256(protocol.encode(candidate['original'])).hexdigest(),
               transformed_body_sha256=sha256(protocol.encode(candidate['transformed'])).hexdigest(),
               original_receipt=before, transformed_receipt=after,
               original_tokens=before['tokens'] if before else None,
               transformed_tokens=after['tokens'] if after else None,
               removed_tokens=result.get('actual_tokens_removed'),
               reduction_percent=result.get('actual_reduction_percent'),
               expected_gross_saving_usd=result.get('provider_gross_saving_usd'),
               expected_modelled_net_usd=result.get('modelled_net_usd'),
               quality=candidate['quality'], cache_state=result.get('cache_state', 'UNKNOWN'),
               estimated_optimization_ms=ESTIMATED_OPTIMIZATION_MS,
               status='QUALIFIED' if result.get('eligible') and result.get('provider_measured')
                      and beta.optimized_disposition(result, beta.ProviderCircuitBreaker()) == 'SIRIUSX_DEDUPLICATE_ONLY'
                      else 'REJECTED', reason=result.get('reason'))
    if source != 'LIVE_GEMINI_COUNT_TOKENS':
        row['status'] = 'TEST_DATA_ONLY'
    state['candidates'].append(row)
    save('qualification-state.json', state)
    return row


async def collect(key, ledger, supervisor, *, transport=None, pace=True):
    plan = preselection()
    source = 'LIVE_GEMINI_COUNT_TOKENS' if transport is None else 'TEST_DATA'
    state = dict(stage='RUNNING', source=source, candidates=[], provider_failures=0,
                 count_operations=0, generation_calls=0, stop_reason=None,
                 initial_preselection=plan['initial'], fallback_order=plan['fallback_in_order'],
                 maximum_checked=12, maximum_qualified=6, automatic_retries=0,
                 maximum_concurrent_count_requests=4, cache_economics='UNVERIFIED')
    operations, breaker = [], beta.ProviderCircuitBreaker()
    rate = RateGate() if pace else None
    save('qualification-state.json', state)
    try:
        async with httpx.AsyncClient(transport=transport, timeout=COUNT_TIMEOUT_SECONDS,
                                     trust_env=False, follow_redirects=False) as client:
            prepared_first = [prepared(index) for index in plan['initial']]
            ident = {candidate['id']: str(uuid4()) for candidate in prepared_first}
            for candidate in prepared_first:
                calibration.guard()
                ledger.admit(ident[candidate['id']])
            jobs = [(candidate, representation, ident[candidate['id']])
                    for candidate in prepared_first for representation in ('ORIGINAL', 'TRANSFORMED')]
            receipts = []
            for offset in range(0, len(jobs), CONCURRENT_LIMIT):
                receipts.extend(await measure_batch(client, ledger, key, jobs[offset:offset+4],
                                                   state, operations, breaker, rate, source=source))
            for i, candidate in enumerate(prepared_first):
                settle(candidate, receipts[2*i], receipts[2*i+1], supervisor, state, source=source)
            if sum(row['status'] == 'QUALIFIED' for row in state['candidates']) < 6:
                for index in plan['fallback_in_order']:
                    if sum(row['status'] == 'QUALIFIED' for row in state['candidates']) >= 6:
                        break
                    candidate = prepared(index)
                    request_id = str(uuid4())
                    calibration.guard(); ledger.admit(request_id)
                    results = await measure_batch(client, ledger, key,
                        [(candidate, 'ORIGINAL', request_id), (candidate, 'TRANSFORMED', request_id)],
                        state, operations, breaker, rate, source=source)
                    settle(candidate, *results, supervisor, state, source=source)
            qualified = sum(row['status'] == 'QUALIFIED' for row in state['candidates'])
            state['stage'] = 'PASSED' if qualified == 6 and source == 'LIVE_GEMINI_COUNT_TOKENS' else 'BLOCKED'
            state['stop_reason'] = None if state['stage'] == 'PASSED' else 'SIX_NOT_QUALIFIED'
    except Stop as error:
        state.update(stage='STOPPED', stop_reason=error.code)
    except Exception:
        state.update(stage='STOPPED', stop_reason='COUNT_QUALIFICATION_FAILED')
    finally:
        state['count_operations'] = sum(op['attempted'] for op in operations)
        state['provider_failures'] = sum(beta.provider_unavailable(op['http_status']) for op in operations)
        save('qualification-state.json', state)
        save('count-operations.json', operations)
    return state


def main():
    logging.disable(logging.CRITICAL)
    if sys.argv[1:] not in ([], ['--clipboard']):
        raise Stop('LAUNCH_ARGUMENT_INVALID')
    calibration.guard()
    preselection()
    if (RUN/'qualification-start.lock').exists() or (RUN/'qualification-state.json').exists():
        raise Stop('QUALIFICATION_ALREADY_STARTED')
    # The user enters the key in this visible local terminal, hidden by getpass.
    ledger = NativeSpendLedger(WORKSPACE/'outputs/siriusx-beta/run/spend.sqlite3',
                               __import__('economics_correction').LIMITS)
    supervisor = mini_policy.ReadyOnlySupervisor()
    descriptor = os.open(RUN/'qualification-start.lock', os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    os.close(descriptor)
    key = None
    try:
        supervisor.startup(warm_workers=2, timeout_seconds=15)
        if not supervisor.ready():
            raise Stop('WORKER_NOT_READY')
        save('prompt-ready.json', dict(ready=True, model=profile.MODEL,
                                       count_only=True, generation_calls=0,
                                       preselected=6, maximum_candidates=12,
                                       maximum_concurrent=4, automatic_retries=0))
        if sys.argv[1:] == ['--clipboard']:
            key = read_clipboard_key()
        else:
            print('COUNT-ONLY qualification. No generations, no retries. Enter Gemini key at hidden prompt.', flush=True)
            key = count_only.read_hidden_key()
        if (not key or not key.isascii() or len(key) > 512 or
                any(char.isspace() for char in key)):
            raise Stop('KEY_INPUT_INVALID')
        result = asyncio.run(collect(key, ledger, supervisor))
        print(json.dumps({name: result[name] for name in ('stage', 'stop_reason',
                            'count_operations', 'provider_failures')}), flush=True)
        return 0 if result['stage'] == 'PASSED' else 1
    finally:
        key = None
        save('prompt-ready.json', dict(ready=False, model=profile.MODEL))
        supervisor.close()


if __name__ == '__main__':
    try:
        code = main()
    except Exception:
        print('COUNT_QUALIFICATION_STOPPED: LOCAL_POLICY_OR_PROVIDER_FAILURE', flush=True)
        code = 1
    raise SystemExit(code)
