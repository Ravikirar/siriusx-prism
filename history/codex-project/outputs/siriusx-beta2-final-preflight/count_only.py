"""Manual count-only preflight. No generation endpoint or retry dispatch path."""
import asyncio
import getpass
from decimal import Decimal
from hashlib import sha256
import json
import logging
import os
from pathlib import Path
import sys
import time
import warnings
from uuid import uuid4

import httpx

from accounting import NativeSpendLedger
import calibration
import economics_correction as economics
import high_duplicate_cohort as h
import native_protocol as p
import prism_gemini38_profile as profile
from siriusx_beta2.cache_applicability import CacheState

HERE = Path(__file__).resolve().parent
WORKSPACE = HERE.parents[1]
MAXIMUM_OPERATIONS = 18  # three cases, at most three successfully measured versions each
ENDPOINT = profile.BASE + ':countTokens'


class Stop(ValueError):
    def __init__(self, code):
        self.code = code
        super().__init__(code)


def record_receipt(native, count, source):
    return dict(model=profile.MODEL, tokens=p.integer(count, zero=False),
        body_sha256=sha256(p.encode(native)).hexdigest(), source=source)


def read_hidden_key():
    if not sys.stdin.isatty():
        raise Stop('HIDDEN_INTERACTIVE_TERMINAL_REQUIRED')
    # Refuse getpass's fallback BEFORE it can read echoed input. Windows uses
    # msvcrt.getwch without printing characters; the terminal itself is visible.
    with warnings.catch_warnings():
        warnings.simplefilter('error', getpass.GetPassWarning)
        return getpass.getpass('Gemini count-only key (hidden; do not paste into chat): ')


def qualify(original, transformed, before, after, *, added_ms=100, quality='PASS',
            privacy=True, route_allowed=True, capacity_ready=True):
    # Both provider receipts must bind to their exact body/model/source. Do not
    # promote heuristic counts or mix a live original with a mock transformed.
    expected = {'model', 'tokens', 'body_sha256', 'source'}
    valid = all(type(item) is dict and set(item) == expected for item in (before, after))
    valid = valid and before['source'] == after['source'] and before['source'] in ('TEST_DATA', 'LIVE_GEMINI_COUNT_TOKENS')
    valid = valid and all(item['model'] == profile.MODEL and type(item['tokens']) is int
        and item['tokens'] > 0 and item['body_sha256'] == sha256(p.encode(body)).hexdigest()
        for body, item in ((original, before), (transformed, after)))
    if not privacy or not route_allowed:
        return dict(strategy='STOP', eligible=False, reason='PRIVACY_OR_ROUTE_BLOCKED')
    if not valid or after['tokens'] > before['tokens']:
        return dict(strategy='NO_OP', eligible=False, reason='NATIVE_COUNT_EVIDENCE_UNVERIFIED', cache_state='UNKNOWN')
    applicability = economics.classify(original, before)
    if profile.cache_mechanism(transformed):
        return dict(strategy='NO_OP', eligible=False, reason='CACHE_REFERENCE_PRESENT', cache_state='UNKNOWN')
    result = economics.preflight(original, before, after['tokens'], added_ms,
        quality=quality, privacy=privacy, route_allowed=route_allowed, capacity_ready=capacity_ready)
    # A TEST DATA result is never authorization for a live optimized call.
    return dict(original_provider_tokens=before['tokens'], transformed_provider_tokens=after['tokens'],
        actual_tokens_removed=before['tokens']-after['tokens'],
        actual_reduction_percent=str((Decimal(before['tokens']-after['tokens']) / before['tokens']) * 100),
        cache_state=applicability.cache_state.value, cache_reason=profile.reason(applicability),
        provider_measured=before['source'] == 'LIVE_GEMINI_COUNT_TOKENS', quality=quality, **result)


async def count(client, ledger, native, key, request_id, *, case, revision, representation, operations, source):
    calibration.guard()
    if profile.cache_mechanism(native) or len(operations) >= MAXIMUM_OPERATIONS:
        raise Stop('COUNT_POLICY_BLOCKED')
    ledger.reserve_native(request_id, ENDPOINT, 3300)
    operation = dict(case=case, revision=revision, representation=representation,
        operation='NON_BILLABLE_TOKEN_COUNT', endpoint_operation='models.countTokens',
        model=profile.MODEL, request_id=request_id, reserved_usd='0', http_status=None,
        body_sha256=sha256(p.encode(native)).hexdigest(), provider_tokens=None, error=None)
    operations.append(operation)
    calibration.atomic(HERE/'run/operations.json', operations)
    calibration.guard()
    body = p.encode({'generateContentRequest': {'model': 'models/'+profile.MODEL, **native}})
    request = client.build_request('POST', ENDPOINT, content=body,
        headers={'x-goog-api-key': key, 'content-type': 'application/json'})
    response, data = None, bytearray()
    started = time.perf_counter()
    try:
        async with asyncio.timeout(30):
            response = await client.send(request, stream=True)
            operation['http_status'] = response.status_code
            if response.status_code != 200:
                raise Stop('PROVIDER_COUNT_HTTP_ERROR')
            async for chunk in response.aiter_bytes():
                data.extend(chunk)
                if len(data) > 4096:
                    raise Stop('PROVIDER_COUNT_RESPONSE_LIMIT')
            value = json.loads(data)
            tokens = p.integer(value['totalTokens'], zero=False)
            if type(value.get('cachedContentTokenCount', 0)) is not int or value.get('cachedContentTokenCount', 0) != 0:
                raise Stop('CACHE_EVIDENCE_CONFLICT')
            operation['provider_tokens'] = tokens
            return record_receipt(native, tokens, source)
    except (httpx.TimeoutException, TimeoutError):
        operation['error'] = 'PROVIDER_COUNT_TIMEOUT'
        raise Stop('PROVIDER_COUNT_TIMEOUT') from None
    except Stop as error:
        operation['error'] = error.code
        raise
    except Exception:
        operation['error'] = 'PROVIDER_COUNT_PROTOCOL_ERROR'
        raise Stop('PROVIDER_COUNT_PROTOCOL_ERROR') from None
    finally:
        operation['wall_clock_latency_ms'] = (time.perf_counter()-started)*1000
        request.headers.pop('x-goog-api-key', None)
        client.cookies.clear()
        data.clear()
        calibration.atomic(HERE/'run/operations.json', operations)
        if response is not None:
            try:
                await asyncio.wait_for(response.aclose(), 1)
            except Exception:
                pass


async def collect(key, ledger, *, transport=None, pause=15):
    source = 'LIVE_GEMINI_COUNT_TOKENS' if transport is None else 'TEST_DATA'
    state = dict(stage='RUNNING', source=source, cases=[], stop_reason=None,
        optimization_enabled=False, generation_calls=0, maximum_operations=MAXIMUM_OPERATIONS)
    operations = []
    before_budget = ledger.snapshot()
    calibration.atomic(HERE/'run/state.json', state)
    last_start = None
    try:
        async with httpx.AsyncClient(transport=transport, timeout=30, trust_env=False,
                follow_redirects=False) as client:
            for nominal in h.RATIOS:
                # A new body after a successful measurement is a permitted
                # density adjustment, never a retry of a failed API operation.
                density, units = nominal, h.UNITS
                for revision in range(1, 4):
                    calibration.guard()
                    original = h.request(nominal, density=density, units=units)
                    transformed, integrity = h.transform(original)
                    native_before, native_after = h.native(original), h.native(transformed)
                    ident = str(uuid4()); ledger.admit(ident)
                    receipts = []
                    for representation, native in (('ORIGINAL', native_before), ('TRANSFORMED', native_after)):
                        if last_start is not None:
                            await asyncio.sleep(max(0, pause-(time.perf_counter()-last_start)))
                        last_start = time.perf_counter()
                        receipts.append(await count(client, ledger, native, key, ident, case=nominal,
                            revision=revision, representation=representation, operations=operations, source=source))
                    result = qualify(native_before, native_after, *receipts, quality=integrity['quality'])
                    row = dict(nominal_duplicate_percent=nominal, measured_revision=revision,
                        constructed_density_percent=density, context_units=units, integrity=integrity,
                        original_receipt=receipts[0], transformed_receipt=receipts[1], **result)
                    state['cases'].append(row)
                    calibration.atomic(HERE/'run/state.json', state)
                    print(json.dumps(dict(case=nominal, density=density,
                        original_tokens=result['original_provider_tokens'], transformed_tokens=result['transformed_provider_tokens'],
                        removed=result['actual_tokens_removed'], eligible=result['eligible'], reason=result['reason'])), flush=True)
                    if receipts[0]['tokens'] > 3300:
                        units -= 1  # successful size observation, new body; no failed-call retry
                        continue
                    if receipts[0]['tokens'] < 3150 and units < 29:
                        units += 1
                        continue
                    if result['eligible'] or result['cache_state'] != CacheState.CACHE_INELIGIBLE.value:
                        break
                    if result['actual_tokens_removed'] >= economics.LIMITS.minimum_duplicate_tokens:
                        break  # Other gate failed; density does not bypass it.
                    if density == 85:
                        break
                    density = 75 if density < 75 else 85
            state['stage'] = 'PREFLIGHT_READY' if source == 'LIVE_GEMINI_COUNT_TOKENS' and any(
                case['eligible'] for case in state['cases']) else 'PREFLIGHT_NOT_READY'
    except Stop as error:
        state.update(stage='STOPPED', stop_reason=error.code)
    except Exception:
        state.update(stage='STOPPED', stop_reason='COUNT_PREFLIGHT_FAILED')
    finally:
        state['provider_operations'] = len(operations)
        calibration.atomic(HERE/'run/state.json', state)
        calibration.atomic(HERE/'run/budget.json', dict(before=before_budget, after=ledger.snapshot()))
    return state


def main():
    logging.disable(logging.CRITICAL)
    run = HERE/'run'; run.mkdir(exist_ok=True)
    if (run/'state.json').exists():
        print('COUNT_PREFLIGHT_ALREADY_STARTED: NO AUTOMATIC REPLAY')
        return 1
    calibration.guard()
    from build_report import preservation
    preservation()
    ledger = NativeSpendLedger(WORKSPACE/'outputs/siriusx-beta/run/spend.sqlite3', economics.LIMITS)
    lock = run/'count-only.lock'
    descriptor = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600); os.close(descriptor)
    key = None
    try:
        calibration.atomic(run/'prompt-ready.json', dict(ready=True, pid=os.getpid(), model=profile.MODEL,
            endpoint_operation='models.countTokens', maximum_operations=MAXIMUM_OPERATIONS,
            maximum_generation_calls=0, new_provider_dollar_reservation='0', no_automatic_retries=True))
        print('Hidden Gemini key prompt ready. COUNTTOKENS ONLY; no generations or retries.', flush=True)
        print('Existing ledger/$1 cap retained. At most 18 counts including successful fixture adjustments.', flush=True)
        key = read_hidden_key()
        if not key or not key.isascii() or len(key) > 512 or any(char.isspace() for char in key):
            raise Stop('KEY_INPUT_INVALID')
        result = asyncio.run(collect(key, ledger))
        print(json.dumps({name: result[name] for name in ('stage', 'stop_reason', 'provider_operations', 'generation_calls')}))
        return 0 if result['stage'] == 'PREFLIGHT_READY' else 1
    finally:
        key = None
        calibration.atomic(run/'prompt-ready.json', dict(ready=False, pid=os.getpid(), model=profile.MODEL))
        lock.unlink(missing_ok=True)


if __name__ == '__main__':
    try:
        code = main()
    except Exception:
        print('COUNT_ONLY_STOPPED: LOCAL_POLICY_OR_INPUT_FAILURE')
        code = 1
    raise SystemExit(code)
