"""Manual, single-use 3-DIRECT + 3-NO_OP-pair calibration. No optimization."""
import asyncio
import getpass
import hashlib
import json
import logging
import os
from pathlib import Path
import sqlite3
import time
from uuid import uuid4

import httpx
from siriusx_beta2 import fixtures as f
from siriusx_beta2.controls import SpendLedger, ParentLedgerGuard
from siriusx_optimizer.enums import PrivacyStatus

import cohort
import native_protocol as p
import prism_gemini38_profile as profile

HERE = Path(__file__).resolve().parent
WORKSPACE = HERE.parents[1]
OPERATIONS = [('DIRECT', False)]*3 + [(r, True) for r in ('DIRECT', 'SIRIUSX')*3]


class Stop(ValueError):
    def __init__(self, code):
        self.code = code
        super().__init__(code)


def atomic(path, metadata):
    temp = path.with_suffix('.tmp')
    with temp.open('w', encoding='utf-8') as stream:
        json.dump(metadata, stream, allow_nan=False, indent=2)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temp, path)


def guard():
    ParentLedgerGuard().check()
    flags = json.loads((WORKSPACE/'outputs/siriusx-beta/run/controls.json').read_text())
    # This separate, user-authorized calibration runs only while the deployed
    # beta remains shut down. It never turns those live controls on.
    if flags != dict(optimization_enabled=False, live_approved=False, shutdown=True,
                     privacy_allowed=True, route_allowed=True):
        raise Stop('CALIBRATION_POLICY_BLOCKED')


def receipt(native, count, source):
    return dict(model=profile.MODEL, tokens=p.integer(count, zero=False),
                body_sha256=hashlib.sha256(p.encode(native)).hexdigest(), source=source)


def admit_campaign(ledger, maximum_new):
    """Conservative full-campaign check; reserve() still checks every dispatch."""
    from decimal import Decimal
    moment = int(time.time())
    with sqlite3.connect(ledger.path.resolve().as_uri()+'?mode=ro', uri=True) as db:
        hour = sum((Decimal(r[0]) for r in db.execute('SELECT amount FROM dispatch WHERE hour=?',
                    (moment//3600,))), Decimal(0))
        day = sum((Decimal(r[0]) for r in db.execute('SELECT amount FROM dispatch WHERE day=?',
                    (moment//86400,))), Decimal(0))
        admitted = db.execute('SELECT count(*) FROM admission WHERE day=?', (moment//86400,)).fetchone()[0]
    snapshot = ledger.snapshot()
    if (Decimal(snapshot['lifetime_reserved_usd'])+maximum_new > 1 or
            hour+maximum_new > profile.LIMITS.money('maximum_hourly_provider_spend_usd') or
            day+maximum_new > profile.LIMITS.money('maximum_daily_provider_spend_usd') or
            admitted+9 > profile.LIMITS.maximum_beta_requests_per_day):
        raise Stop('SPENDING_OR_DAILY_ADMISSION_CAP')


async def observe(client, ledger, request_id, suffix, body, key):
    guard()
    is_count = suffix == ':countTokens'
    reserve = profile.LIMITS.money('count_reservation_usd') if is_count else (
        4095*profile.LIMITS.money('input_usd_per_million') +
        512*profile.LIMITS.money('output_usd_per_million'))/1000000
    ledger.reserve(request_id, reserve)
    guard()
    request = client.build_request('POST', profile.BASE+suffix, content=p.encode(body),
                                  headers={'x-goog-api-key': key, 'content-type': 'application/json'})
    response = None
    parser = p.SSE() if suffix.startswith(':streamGenerateContent') else None
    started = time.perf_counter()
    ttft, size, data = None, 0, bytearray()
    try:
        async with asyncio.timeout(30):
            response = await client.send(request, stream=True)
            if response.status_code != 200:
                raise Stop('PROVIDER_HTTP_ERROR')
            async for chunk in response.aiter_bytes():
                size += len(chunk)
                if size > 65536:
                    raise Stop('PROVIDER_RESPONSE_LIMIT')
                if parser is not None:
                    parser.feed(chunk)
                    if ttft is None and parser.text:
                        ttft = (time.perf_counter()-started)*1000
                else:
                    data.extend(chunk)
            if is_count:
                value = json.loads(data)
                count = p.integer(value['totalTokens'], zero=False)
                return dict(http_status=200, count=count, latency_ms=(time.perf_counter()-started)*1000)
            if parser is not None:
                parser.finish()
                text, usage, model = parser.text, parser.counts, parser.model
            else:
                value = json.loads(data)
                text, _ = p.candidate(value, final=True)
                usage, model = p.usage(value), p.model_id(value['modelVersion'])
            if not f.output_quality(text):
                raise Stop('QUALITY_FAIL')
            if usage['candidatesTokenCount']+(usage['thoughtsTokenCount'] or 0) > 512:
                raise Stop('OUTPUT_CAP_EXCEEDED')
            return dict(http_status=200, usage=usage, model=model, quality='PASS',
                        latency_ms=(time.perf_counter()-started)*1000, ttft_ms=ttft)
    except TimeoutError:
        raise Stop('PROVIDER_TIMEOUT') from None
    except Stop:
        raise
    except Exception:
        raise Stop('PROVIDER_PROTOCOL_ERROR') from None
    finally:
        request.headers.pop('x-goog-api-key', None)
        client.cookies.clear()
        data.clear()
        if parser is not None:
            parser.text, parser.buffer, parser.lines = '', bytearray(), []
        if response is not None:
            try:
                await asyncio.wait_for(response.aclose(), 1)
            except Exception:
                pass


async def collect(key, ledger, run, *, transport=None, pause=15, source='LIVE_GEMINI_COUNT_TOKENS'):
    # Mock HTTP transport is for offline tests only. The launcher exposes none.
    pipe = profile.pipeline()
    state = dict(model=profile.MODEL, stage='RUNNING', records=[], stop_reason=None,
                 direct_repeatability='UNVERIFIED', noop_parity='UNVERIFIED', streaming='UNVERIFIED')
    last_started = None
    atomic(run/'state.json', state)
    try:
        async with httpx.AsyncClient(transport=transport, timeout=30, trust_env=False,
                                     follow_redirects=False) as client:
            for order, (route, stream) in enumerate(OPERATIONS, 1):
                guard()
                if last_started is not None:
                    await asyncio.sleep(max(0, pause-(time.perf_counter()-last_started)))
                last_started = time.perf_counter()
                original = cohort.request(30, stream=stream)
                chat = f.render(original)
                direct_native = cohort.native(original)
                if route == 'SIRIUSX':
                    prepared = pipe.prepare(chat, p.encode(chat))
                    pipe.authorize_dispatch(prepared)
                    if prepared.body != p.encode(chat) or prepared.route.model != profile.MODEL:
                        raise Stop('NO_OP_BODY_PARITY_FAIL')
                    outbound = f.native(json.loads(prepared.body))
                    outbound['generationConfig']['thinkingConfig'] = {'thinkingLevel': 'low'}
                else:
                    outbound = direct_native
                if outbound != direct_native or profile.cache_mechanism(outbound):
                    raise Stop('OUTBOUND_PARITY_FAIL')
                request_id = str(uuid4())
                ledger.admit(request_id)
                measured = await observe(client, ledger, request_id, ':countTokens',
                    {'generateContentRequest': {'model': 'models/'+profile.MODEL, **outbound}}, key)
                proof = receipt(outbound, measured['count'], source)
                # Exclude over-threshold requests before generation. No resizing,
                # automatic retry, or fallback live dispatch is performed here.
                if measured['count'] >= 4096:
                    raise Stop('ORIGINAL_EXCEEDS_CACHE_MINIMUM')
                result = await observe(client, ledger, request_id,
                    ':streamGenerateContent?alt=sse' if stream else ':generateContent', outbound, key)
                if result['usage']['promptTokenCount'] != measured['count']:
                    raise Stop('INPUT_ACCOUNTING_MISMATCH')
                if result['usage']['cachedContentTokenCount'] not in (None, 0):
                    raise Stop('CACHE_EVIDENCE_CONFLICT')
                state['records'].append(dict(order=order, route=route, stream=stream,
                    original_count=measured['count'], count_latency_ms=measured['latency_ms'],
                    body_sha256=proof['body_sha256'], body_bytes=len(p.encode(outbound)),
                    source=source, strategy='NO_OP', request_body_parity='PASS', **result))
                values = state['records']
                if len({r['original_count'] for r in values}) != 1 or len({r['model'] for r in values}) != 1:
                    raise Stop('REPEATABILITY_FAIL')
                if order == 3:
                    state['direct_repeatability'] = 'PASS'
                atomic(run/'state.json', state)
                print(json.dumps(dict(order=order, route=route, stream=stream, result='PASS')), flush=True)
            state.update(stage='CALIBRATION_PASSED', noop_parity='PASS', streaming='PASS')
    except Stop as error:
        state.update(stage='STOPPED', stop_reason=error.code)
    except Exception:
        state.update(stage='STOPPED', stop_reason='CALIBRATION_FAILED')
    finally:
        pipe.shutdown_plugins()
        atomic(run/'state.json', state)
    return state


def main():
    logging.disable(logging.CRITICAL)
    run = HERE/'run'
    run.mkdir(exist_ok=True)
    if (run/'state.json').exists():
        print('CALIBRATION_ALREADY_STARTED_OR_STOPPED: NO REPLAY')
        return 1
    guard()
    # Shared durable ledger; historical charges are never copied/reset/refunded.
    ledger = SpendLedger(WORKSPACE/'outputs/siriusx-beta/run/spend.sqlite3', profile.LIMITS)
    before = ledger.snapshot()
    maximum_new = 9*(profile.LIMITS.money('count_reservation_usd') +
        (4095*profile.LIMITS.money('input_usd_per_million')+512*profile.LIMITS.money('output_usd_per_million'))/1000000)
    admit_campaign(ledger, maximum_new)
    # O_EXCL single-run lock. Failed reservations and journals remain retained.
    lock = run/'calibration.lock'
    descriptor = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    os.close(descriptor)
    key = None
    try:
        atomic(run/'prompt-ready.json', dict(model=profile.MODEL, ready=True, pid=os.getpid(),
            maximum_generations=9, maximum_provider_operations=18,
            maximum_new_reservation_usd=str(maximum_new), optimization_enabled=False))
        print('Hidden local Gemini key prompt ready. 9 NO_OP generations, 18 maximum calls; no retries.', flush=True)
        print('Existing ledger/$1 cap. Optimization remains disabled; mini-tranche economics currently blocked.', flush=True)
        if not sys.stdin.isatty():
            raise Stop('HIDDEN_INTERACTIVE_TERMINAL_REQUIRED')
        key = getpass.getpass('Gemini calibration key (hidden): ')
        if not key or len(key) > 512 or any(c.isspace() for c in key):
            raise Stop('KEY_INPUT_INVALID')
        guard()
        result = asyncio.run(collect(key, ledger, run))
        atomic(run/'budget.json', dict(before=before, after=ledger.snapshot()))
        print(json.dumps({k: result[k] for k in ('stage', 'stop_reason', 'direct_repeatability', 'noop_parity', 'streaming')}))
        return 0 if result['stage'] == 'CALIBRATION_PASSED' else 1
    finally:
        key = None
        lock.unlink(missing_ok=True)


if __name__ == '__main__':
    import sys
    try:
        status = main()
    except Exception:
        print('GEMINI38_CALIBRATION_STOPPED: LOCAL_PREFLIGHT_OR_INPUT_FAILED')
        status = 1
    raise SystemExit(status)
