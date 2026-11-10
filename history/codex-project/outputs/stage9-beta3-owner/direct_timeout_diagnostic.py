"""One direct Gemini generation, then one Beta.3 POST only for a fast direct success.

The key is read once from a hidden local prompt. Only metadata is retained.
"""
import asyncio
import getpass
import json
import sys
import time
from pathlib import Path
from uuid import uuid4

import httpx

import owner_live_smoke as smoke
from siriusx_beta2.errors import BetaError
from siriusx_beta2_stage7.accounting import NativeSpendLedger
from siriusx_beta2_stage7 import native_protocol, prism_gemini38_profile as profile
from siriusx_beta3.adapter import native
from siriusx_optimizer.gateway.security import disable_transport_logging

REPORT = Path(__file__).with_name('STAGE9_TIMEOUT_DIAGNOSTIC.json')
ENDPOINT = profile.BASE + ':generateContent'


async def direct(key):
    disable_transport_logging()
    ledger = NativeSpendLedger(smoke.STATE / 'spend.sqlite3', profile.LIMITS)
    request_id = str(uuid4())
    ledger.admit(request_id)
    # A conservative upper input bound keeps the existing per-request and $1
    # limits binding. This is a held reservation, not claimed provider cost.
    hold = ledger.reserve_native(request_id, ENDPOINT, 3300)
    result = {'success': False, 'http_status': None, 'response_header_latency_ms': None,
              'total_latency_ms': None, 'failure_stage': 'UNKNOWN',
              'exception_class_code': None, 'generation_calls': 0,
              'reserved_usd': str(hold)}
    timeout = httpx.Timeout(connect=10, read=60, write=10, pool=5)
    started = time.perf_counter()
    try:
        async with httpx.AsyncClient(timeout=timeout, trust_env=False,
                                     follow_redirects=False,
                                     limits=httpx.Limits(max_connections=1)) as client:
            request = client.build_request('POST', ENDPOINT,
                content=native_protocol.encode(native(smoke.BODY)),
                headers={'x-goog-api-key': key, 'content-type': 'application/json'})
            response = None
            try:
                result['generation_calls'] = 1
                response = await asyncio.wait_for(client.send(request, stream=True), timeout=60)
                result['response_header_latency_ms'] = round((time.perf_counter()-started)*1000, 3)
                result['http_status'] = response.status_code
                result['failure_stage'] = 'NONE'
                if response.status_code != 200:
                    result['failure_stage'] = 'PROVIDER_HTTP_STATUS'
                    return result
                data = bytearray()
                async for chunk in response.aiter_bytes():
                    data.extend(chunk)
                    if len(data) > profile.LIMITS.maximum_response_bytes:
                        result['failure_stage'] = 'RESPONSE_BODY_LIMIT'
                        return result
                value = json.loads(data)
                text, _done = native_protocol.candidate(value, final=True)
                native_protocol.usage(value)
                native_protocol.model_id(value['modelVersion'])
                result['success'] = bool(text)
                if not result['success']:
                    result['failure_stage'] = 'EMPTY_COMPLETION'
            finally:
                request.headers.pop('x-goog-api-key', None)
                if response is not None:
                    await response.aclose()
    except (asyncio.TimeoutError, httpx.TimeoutException) as error:
        result['failure_stage'] = ('RESPONSE_HEADERS_TIMEOUT' if result['response_header_latency_ms'] is None
                                   else 'RESPONSE_BODY_TIMEOUT')
        result['exception_class_code'] = type(error).__name__
    except httpx.TransportError as error:
        result['failure_stage'] = smoke.transport_stage(error)
        result['exception_class_code'] = type(error).__name__
    except (ValueError, KeyError, TypeError, UnicodeError) as error:
        result['failure_stage'] = 'RESPONSE_BODY_PROTOCOL'
        result['exception_class_code'] = type(error).__name__
    finally:
        result['total_latency_ms'] = round((time.perf_counter()-started)*1000, 3)
        result['spend_used_usd'] = ledger.snapshot()['lifetime_reserved_usd']
    return result


def main():
    smoke.preflight()
    key = getpass.getpass('Current Gemini key (hidden): ')
    if type(key) is not str or not 20 <= len(key) <= 256 or any(ord(c) < 33 or ord(c) > 126 for c in key):
        raise RuntimeError('RUNTIME_KEY_INVALID')
    result = {'version': '0.1.0-beta.3', 'direct': None,
              'second_prism_request': False, 'diagnosis': None,
              'code_changed': False, 'version_changed': False}
    try:
        result['direct'] = asyncio.run(direct(key))
        measured = result['direct']
        if not measured['success']:
            result['diagnosis'] = 'PROVIDER_OR_NETWORK_TIMEOUT' if (
                measured['failure_stage'].endswith('TIMEOUT')) else 'DIRECT_PROVIDER_FAILURE'
        elif measured['total_latency_ms'] > 30000:
            result['diagnosis'] = 'BETA3_UPSTREAM_TIMEOUT_TOO_SHORT'
        else:
            result['second_prism_request'] = True
            prism = smoke.run(key=key, report_name='STAGE9_SECOND_PRISM_METADATA.json')
            result['prism'] = prism
            result['diagnosis'] = ('STAGE9_PASSED' if prism['smoke'] == 'PASSED' else
                'PRISM_PROVIDER_PATH_TIMEOUT' if prism.get('reason') == 'UPSTREAM_TIMEOUT' else
                'PRISM_OTHER_FAILURE')
    finally:
        key = None
        REPORT.write_text(json.dumps(result, indent=2, sort_keys=True) + '\n', encoding='utf-8')
        print(json.dumps(result, sort_keys=True), flush=True)


if __name__ == '__main__':
    try:
        main()
    except BetaError as error:
        print(json.dumps({'status': 'STOP', 'reason': error.code.value}), flush=True)
    except Exception as error:
        # Never include HTTP/credential-bearing exception messages or tracebacks.
        print(json.dumps({'status': 'STOP', 'exception_class_code': type(error).__name__}), flush=True)
