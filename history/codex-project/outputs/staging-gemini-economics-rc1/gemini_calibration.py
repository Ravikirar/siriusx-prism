"""Native-usage Gemini staging. Hidden local key input; no retries or raw logs."""
# ruff: noqa: BLE001 -- External failures are fixed metadata codes only.
import argparse
import asyncio
import getpass
import json
import logging
import math
import os
import statistics
import sys
from decimal import Decimal
from pathlib import Path
from time import perf_counter

import gemini_protocol as p
import httpx

ROOT = Path(__file__).resolve().parent
PROFILES = ('staging-gemini-economics-rc1', 'staging-openai-economics-rc1', 'staging-inception-rc1', 'staging-rc1')
STATE_FIELDS = {'status', 'stop_reason', 'records', 'repeatability', 'proof'}
RECORD_FIELDS = {'order', 'operation', 'route', 'stream', 'http_status', 'latency_ms', 'ttft_ms',
    'modelVersion', 'countTokens', 'promptTokenCount', 'cachedContentTokenCount', 'candidatesTokenCount',
    'thoughtsTokenCount', 'totalTokenCount', 'chat_body_sha256', 'chat_body_byte_length',
    'native_body_sha256', 'native_body_byte_length', 'count_body_sha256', 'count_body_byte_length',
    'upstream_body_parity', 'adapter_prepare_latency_ms', 'quality', 'error', 'provider_cost_estimate_usd',
    'provider_cost_lower_bound_usd', 'provider_cost_upper_bound_usd', 'cost_basis'}


def atomic(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = json.dumps(value, ensure_ascii=True, allow_nan=False, indent=2)
    temp = path.with_suffix('.tmp')
    with temp.open('w', encoding='utf-8') as file:
        file.write(raw)
        file.flush()
        os.fsync(file.fileno())
    os.replace(temp, path)


def config():
    try:
        c = json.loads((ROOT / 'config.json').read_text())
        expected = {'provider', 'model', 'maximum_total_attempts', 'total_spend_ceiling_usd',
            'per_request_spend_ceiling_usd', 'count_request_reservation_usd', 'input_cost_per_million_usd',
            'cached_input_cost_per_million_usd', 'output_cost_per_million_usd', 'maximum_input_tokens',
            'maximum_output_tokens', 'maximum_body_bytes', 'timeout_seconds', 'minimum_interval_seconds',
            'optimization_infrastructure_usd_per_second', 'latency_penalty_usd_per_ms', 'active_strategy',
            'pricing_checked_date', 'pricing_basis', 'pricing_source'}
        assert set(c) == expected and c['provider'] == 'GEMINI' and c['model'] == p.MODEL and c['active_strategy'] == 'NO_OP'
        for key, limit in [('maximum_total_attempts', 113), ('maximum_input_tokens', 24576),
                ('maximum_output_tokens', 512), ('maximum_body_bytes', 24000), ('timeout_seconds', 30)]:
            assert type(c[key]) is int and 0 < c[key] <= limit
        assert type(c['minimum_interval_seconds']) is int and 12 <= c['minimum_interval_seconds'] <= 60
        for name in ('total_spend_ceiling_usd', 'per_request_spend_ceiling_usd', 'count_request_reservation_usd',
                'input_cost_per_million_usd', 'cached_input_cost_per_million_usd', 'output_cost_per_million_usd'):
            assert type(c[name]) is str and Decimal(c[name]).is_finite() and 0 < Decimal(c[name]) <= 10
        assert Decimal(c['total_spend_ceiling_usd']) <= 1 and Decimal(c['per_request_spend_ceiling_usd']) <= Decimal('.02')
        assert Decimal(c['count_request_reservation_usd']) <= Decimal(c['per_request_spend_ceiling_usd'])
        assert Decimal(c['cached_input_cost_per_million_usd']) <= Decimal(c['input_cost_per_million_usd'])
        for name in ('optimization_infrastructure_usd_per_second', 'latency_penalty_usd_per_ms'):
            v = c[name]
            assert v is None or (type(v) is str and Decimal(v).is_finite() and 0 <= Decimal(v) <= 10)
        assert c['pricing_source'] == 'https://ai.google.dev/gemini-api/docs/pricing'
        assert c['pricing_basis'] == 'CONFIGURABLE_PAID_STANDARD_TEXT_SNAPSHOT_NOT_ACCOUNT_BILL'
        assert c['pricing_checked_date'] == '2026-09-27'
        registry = json.loads((ROOT / 'registry.json').read_text())['providers'][0]
        assert registry['route'] == {'provider': 'GEMINI', 'model': p.MODEL, 'endpoint': p.GENERATE}
        for source, target in [('input_cost_per_million_usd', 'input_cost_per_million'),
                ('cached_input_cost_per_million_usd', 'cached_input_cost_per_million'), ('output_cost_per_million_usd', 'output_cost_per_million')]:
            assert Decimal(c[source]) == Decimal(registry['pricing'][target])
        return c
    except Exception:
        raise p.Stop('HARNESS_FAILED') from None


def inherited():
    try:
        value = json.loads((ROOT.parent / 'staging-inception-rc1/run/spend-ledger.json').read_text())
        assert value == {'attempts': 87, 'charged_or_reserved_usd': '0.03835523', 'model': 'mercury-2.5'}
        # The unused OpenAI profile must not run concurrently or acquire spend.
        other = json.loads((ROOT.parent / 'staging-openai-economics-rc1/run/ledger.json').read_text())
        assert other == {'inherited': {'attempts': 87, 'charged_or_reserved_usd': '0.03835523'}, 'new_attempts': 0, 'new_charged_or_reserved_usd': '0'}
        return {'attempts': value['attempts'], 'charged_or_reserved_usd': value['charged_or_reserved_usd']}
    except Exception:
        raise p.Stop('CAP_REACHED') from None


class Ledger:
    def __init__(self, cfg, root):
        self.cfg, self.path, self.base = cfg, Path(root) / 'ledger.json', inherited()
        self.attempts, self.charged = 0, Decimal(0)
        if self.path.exists():
            try:
                v = json.loads(self.path.read_text())
                assert set(v) == {'inherited', 'new_attempts', 'new_charged_or_reserved_usd'} and v['inherited'] == self.base
                assert type(v['new_attempts']) is int and 0 <= v['new_attempts'] <= 26
                self.attempts, self.charged = v['new_attempts'], Decimal(v['new_charged_or_reserved_usd'])
                assert self.charged.is_finite() and self.charged >= 0
            except Exception:
                raise p.Stop('CAP_REACHED') from None

    def save(self):
        atomic(self.path, {'inherited': self.base, 'new_attempts': self.attempts, 'new_charged_or_reserved_usd': str(self.charged)})

    def generation_reserve(self):
        return (self.cfg['maximum_input_tokens'] * Decimal(self.cfg['input_cost_per_million_usd']) +
            self.cfg['maximum_output_tokens'] * Decimal(self.cfg['output_cost_per_million_usd'])) / 1000000

    def admit(self, count_calls, generation_calls):
        reserve = self.generation_reserve()
        money = reserve * generation_calls + Decimal(self.cfg['count_request_reservation_usd']) * count_calls
        if inherited() != self.base or self.base['attempts'] + self.attempts + count_calls + generation_calls > self.cfg['maximum_total_attempts']:
            raise p.Stop('CAP_REACHED')
        if reserve > Decimal(self.cfg['per_request_spend_ceiling_usd']) or Decimal(self.base['charged_or_reserved_usd']) + self.charged + money > Decimal(self.cfg['total_spend_ceiling_usd']):
            raise p.Stop('CAP_REACHED')
        return money

    def reserve(self, operation):
        self.admit(int(operation == 'COUNT'), int(operation == 'GENERATE'))
        reserve = Decimal(self.cfg['count_request_reservation_usd']) if operation == 'COUNT' else self.generation_reserve()
        self.attempts += 1
        self.charged += reserve
        self.save()
        return reserve

    def settle_generation(self, reserve, upper_cost):
        if not 0 <= upper_cost <= reserve:
            raise p.Stop('CAP_REACHED')
        self.charged += upper_cost - reserve
        self.save()
        # countTokens reservations remain charged/reserved. No unsupported
        # assumption about endpoint price or free-tier account billing.


def prepared():
    return {'status': 'PREPARED', 'stop_reason': 'NONE', 'records': [], 'repeatability': None, 'proof': None}


def checked_record(value):
    try:
        assert type(value) is dict and set(value) == RECORD_FIELDS
        assert type(value['order']) is int and 1 <= value['order'] <= 26
        assert value['operation'] in {'COUNT', 'GENERATE'} and value['route'] in {'DIRECT', 'SIRIUSX'}
        assert type(value['stream']) is bool and value['quality'] in {'PASS', 'FAIL', 'UNKNOWN', 'NOT_APPLICABLE'} and value['error'] in p.CODES
        known = [p.metadata(v) for v in p.known_chat_bodies()]
        assert {'sha256': value['chat_body_sha256'], 'byte_length': value['chat_body_byte_length']} in known
        native = [p.native_for_chat(v) for v in p.known_chat_bodies()]
        assert {'sha256': value['native_body_sha256'], 'byte_length': value['native_body_byte_length']} in [p.metadata(v) for v in native]
        assert {'sha256': value['count_body_sha256'], 'byte_length': value['count_body_byte_length']} in [p.metadata(p.count_body(v)) for v in native]
        for name in ('latency_ms', 'ttft_ms', 'adapter_prepare_latency_ms'):
            v = value[name]
            assert v is None or (type(v) in (int, float) and math.isfinite(v) and 0 <= v <= 120000)
        assert value['http_status'] is None or (type(value['http_status']) is int and 100 <= value['http_status'] <= 599)
        assert value['upstream_body_parity'] in (None, True, False)
        for name in ('countTokens', 'promptTokenCount', 'cachedContentTokenCount', 'candidatesTokenCount', 'thoughtsTokenCount', 'totalTokenCount'):
            if value[name] is not None:
                p.integer(value[name])
        assert value['modelVersion'] is None or p.model_id(value['modelVersion'])
        for name in ('provider_cost_estimate_usd', 'provider_cost_lower_bound_usd', 'provider_cost_upper_bound_usd'):
            v = value[name]
            assert v is None or (type(v) is str and Decimal(v).is_finite() and 0 <= Decimal(v) <= 1)
        assert value['cost_basis'] in {'UNAVAILABLE', 'NOT_RECONCILED_RESERVATION_RETAINED',
            'OBSERVED_USAGE_CONFIGURED_PAID_RATES_NOT_INVOICE', 'CACHE_UNREPORTED_COST_RANGE_NOT_INVOICE'}
        if value['error'] == 'NONE':
            assert value['http_status'] == 200
            if value['operation'] == 'COUNT':
                assert value['countTokens'] > 0 and value['quality'] == 'NOT_APPLICABLE'
            else:
                assert value['quality'] == 'PASS' and value['promptTokenCount'] == value['countTokens']
                p.usage({'usageMetadata': {k: value[k] for k in ('promptTokenCount', 'cachedContentTokenCount', 'candidatesTokenCount', 'thoughtsTokenCount', 'totalTokenCount') if value[k] is not None}})
                assert value['route'] != 'SIRIUSX' or value['upstream_body_parity'] is True
        return value
    except Exception:
        raise p.Stop('HARNESS_FAILED') from None


def stats(rows):
    values = [v['promptTokenCount'] for v in rows]
    if len(rows) != 5 or any(v['error'] != 'NONE' or v['route'] != 'DIRECT' or v['operation'] != 'GENERATE' for v in rows):
        raise p.Stop('ACCOUNTING_INCONSISTENT')
    result = {'samples': 5, 'minimum': min(values), 'maximum': max(values), 'median': statistics.median(values),
        'absolute_spread': max(values) - min(values), 'percentage_spread': str(Decimal(max(values) - min(values)) / min(values) * 100)}
    if len({v['native_body_sha256'] for v in rows}) != 1 or len({v['modelVersion'] for v in rows}) != 1 or result['absolute_spread']:
        raise p.Stop('ACCOUNTING_INCONSISTENT')
    return result


def validate_state(state):
    try:
        assert type(state) is dict and set(state) == STATE_FIELDS
        assert state['status'] in {'PREPARED', 'IN_FLIGHT', 'STOPPED', 'ACCOUNTING_COMPLETE', 'IN_FLIGHT_PROOF', 'PROOF_COMPLETE'}
        assert state['stop_reason'] in p.CODES and type(state['records']) is list and len(state['records']) <= 26
        for n, record in enumerate(state['records']):
            checked_record(record)
            assert record['order'] == n + 1 and record['operation'] == ('COUNT' if n % 2 == 0 else 'GENERATE')
            assert record['route'] == ('DIRECT' if n < 10 or n in {10, 11, 14, 15, 18, 19, 22, 23} else 'SIRIUSX')
            assert record['stream'] == (n >= 10)
            if n % 2 and record['error'] == 'NONE':
                assert record['countTokens'] == state['records'][n - 1]['countTokens']
        if state['status'] == 'PREPARED':
            assert not state['records'] and state['repeatability'] is None and state['proof'] is None
        if state['repeatability'] is not None:
            assert state['repeatability'] == stats(state['records'][1:10:2])
        if state['status'] in {'ACCOUNTING_COMPLETE', 'IN_FLIGHT_PROOF', 'PROOF_COMPLETE'}:
            assert len(state['records']) >= 22 and state['repeatability'] is not None
            generations = state['records'][1:22:2]
            assert all(v['error'] == 'NONE' for v in state['records'][:22])
            assert len({v['promptTokenCount'] for v in generations}) == len({v['modelVersion'] for v in generations}) == len({v['native_body_sha256'] for v in generations}) == 1
        if state['proof'] is not None:
            from gemini_proof import checked_proof
            checked_proof(state['proof'])
            assert state['status'] == 'PROOF_COMPLETE' and len(state['records']) == 26
        return state
    except Exception:
        raise p.Stop('HARNESS_FAILED') from None


def empty_record(order, operation, route, stream, chat, native):
    value = dict.fromkeys(RECORD_FIELDS)
    value.update(order=order, operation=operation, route=route, stream=stream,
        quality='NOT_APPLICABLE' if operation == 'COUNT' else 'UNKNOWN', error='NONE', cost_basis='UNAVAILABLE')
    for prefix, body in (('chat', chat), ('native', native), ('count', p.count_body(native))):
        meta = p.metadata(body)
        value[prefix + '_body_sha256'], value[prefix + '_body_byte_length'] = meta['sha256'], meta['byte_length']
    return value


async def read_json(response):
    body = bytearray()
    try:
        async for part in response.aiter_bytes():
            body.extend(part)
            if len(body) > 65536:
                raise p.Stop('USAGE_INVALID')
        return json.loads(body)
    except p.Stop:
        raise
    except Exception:
        raise p.Stop('USAGE_INVALID') from None
    finally:
        body.clear()


async def observe(client, cfg, ledger, key, *, order, operation, route, stream, chat, count=None):
    if operation not in {'COUNT', 'GENERATE'} or route not in {'DIRECT', 'SIRIUSX'} or type(stream) is not bool:
        raise p.Stop('HARNESS_FAILED')
    native = p.native_for_chat(chat)
    if max(len(chat), len(native), len(p.count_body(native))) > cfg['maximum_body_bytes']:
        raise p.Stop('CAP_REACHED')
    if operation == 'GENERATE' and (type(count) is not int or not 0 < count <= cfg['maximum_input_tokens']):
        raise p.Stop('USAGE_INVALID')
    value = empty_record(order, operation, route, stream, chat, native)
    value['countTokens'] = count
    if operation == 'COUNT':
        endpoint, body, headers = p.COUNT, p.count_body(native), {'x-goog-api-key': key}
    elif route == 'DIRECT':
        endpoint, body, headers = p.STREAM if stream else p.GENERATE, native, {'x-goog-api-key': key}
    else:
        endpoint, body, headers = p.GATEWAY, chat, {'authorization': 'Bearer ' + key}
    headers.update({'content-type': 'application/json', 'accept-encoding': 'identity'})
    request = client.build_request('POST', endpoint, content=body, headers=headers)
    reserve = ledger.reserve(operation)
    response, parser = None, None
    started = perf_counter()
    try:
        response = await client.send(request, stream=True, follow_redirects=False)
        value['http_status'] = response.status_code
        if response.status_code != 200:
            raise p.Stop('HTTP_ERROR')
        if operation == 'COUNT':
            data = await read_json(response)
            value['countTokens'] = p.integer(data['totalTokens'], zero=False)
            if value['countTokens'] > cfg['maximum_input_tokens']:
                raise p.Stop('CAP_REACHED')
            value['cost_basis'] = 'NOT_RECONCILED_RESERVATION_RETAINED'
        else:
            if stream:
                parser = p.SSE()
                async for chunk in response.aiter_bytes():
                    before = len(parser.text)
                    parser.feed(chunk)
                    if len(parser.text) > before and value['ttft_ms'] is None:
                        value['ttft_ms'] = (perf_counter() - started) * 1000
                parser.finish()
                text, counts, model = parser.text, parser.counts, parser.model
            else:
                data = await read_json(response)
                text, done = p.candidate(data, final=True)
                if not done:
                    raise p.Stop('QUALITY_FAIL')
                counts, model = p.usage(data), p.model_id(data['modelVersion'])
            value.update(counts)
            value['modelVersion'] = model
            value['quality'] = 'PASS' if text.strip() == p.EXPECTED else 'FAIL'
            if value['quality'] != 'PASS':
                raise p.Stop('QUALITY_FAIL')
            if counts['promptTokenCount'] != count:
                raise p.Stop('ACCOUNTING_INCONSISTENT')
            if counts['candidatesTokenCount'] + (counts['thoughtsTokenCount'] or 0) > cfg['maximum_output_tokens']:
                raise p.Stop('CAP_REACHED')
            if route == 'SIRIUSX':
                probe = (await client.get(p.PROBE)).json()
                expected = {'chat_body': p.metadata(chat), 'native_body': p.metadata(native),
                    'endpoint': 'STREAM_GENERATE_CONTENT' if stream else 'GENERATE_CONTENT'}
                value['upstream_body_parity'] = all(probe[k] == v for k, v in expected.items())
                preparation = probe['adapter_prepare_latency_ms']
                if type(preparation) not in (int, float) or not math.isfinite(preparation) or not 0 <= preparation <= 30000:
                    raise p.Stop('PARITY_FAIL')
                value['adapter_prepare_latency_ms'] = preparation
                if not value['upstream_body_parity']:
                    raise p.Stop('PARITY_FAIL')
            value.update(p.prices(cfg, counts))
            ledger.settle_generation(reserve, Decimal(value['provider_cost_upper_bound_usd']))
    except (httpx.TimeoutException, asyncio.TimeoutError):
        value['error'] = 'TIMEOUT'
    except httpx.HTTPError:
        value['error'] = 'NETWORK_ERROR'
    except p.Stop as exc:
        value['error'] = str(exc)
    except Exception:
        value['error'] = 'HARNESS_FAILED'
    finally:
        value['latency_ms'] = (perf_counter() - started) * 1000
        request.headers.pop('authorization', None)
        request.headers.pop('x-goog-api-key', None)
        client.cookies.clear()
        if response is not None:
            try:
                await asyncio.wait_for(response.aclose(), 1)
            except Exception:  # noqa: S110 -- Never log credential-bearing cleanup errors.
                pass
        if parser is not None:
            parser.text, parser.buffer, parser.lines = '', bytearray(), []
        key, headers, body, native, chat, response = (None,) * 6
    return checked_record(value)


async def pair(client, cfg, ledger, state, key, *, route, stream, chat, proof=False):
    count = None
    for operation in ('COUNT', 'GENERATE'):
        await asyncio.sleep(cfg['minimum_interval_seconds'])
        state['status'] = 'IN_FLIGHT_PROOF' if proof else 'IN_FLIGHT'
        atomic(ROOT / 'run/state.json', state)
        record = await asyncio.wait_for(observe(client, cfg, ledger, key, order=len(state['records']) + 1,
            operation=operation, route=route, stream=stream, chat=chat, count=count), cfg['timeout_seconds'])
        state['records'].append(record)
        atomic(ROOT / 'run/state.json', state)
        if record['error'] != 'NONE':
            raise p.Stop(record['error'])
        count = record['countTokens']


async def collect(client, cfg, ledger, state, key):
    if state != prepared() or ledger.attempts:
        raise p.Stop('HARNESS_FAILED')
    ledger.admit(11, 11)
    for _ in range(5):
        await pair(client, cfg, ledger, state, key, route='DIRECT', stream=False, chat=p.encode(p.payload(False)))
    state['repeatability'] = stats(state['records'][1:10:2])
    for route in ('DIRECT', 'SIRIUSX', 'DIRECT', 'SIRIUSX', 'DIRECT', 'SIRIUSX'):
        await pair(client, cfg, ledger, state, key, route=route, stream=True, chat=p.encode(p.payload(True)))
        generations = state['records'][1::2]
        if len({r['promptTokenCount'] for r in generations}) != 1 or len({r['modelVersion'] for r in generations}) != 1:
            raise p.Stop('ACCOUNTING_INCONSISTENT')
    state['status'] = 'ACCOUNTING_COMPLETE'
    validate_state(state)
    # No optimization in this launcher, even when all calibration checks pass.


def report(state, ledger):
    validate_state(state)
    passed = state['status'] in {'ACCOUNTING_COMPLETE', 'IN_FLIGHT_PROOF', 'PROOF_COMPLETE'}
    result = {'provider': 'GEMINI', 'model': p.MODEL, 'stage': state['status'],
        'functional_parity': 'PASSED' if passed else 'UNVERIFIED',
        'native_input_accounting': 'PASSED' if passed else 'UNVERIFIED',
        'request_semantic_parity': 'PASSED' if passed else 'UNVERIFIED',
        'streaming_parity': 'PASSED' if passed else 'UNVERIFIED',
        'output_quality_parity': 'PASSED' if passed else 'UNVERIFIED',
        'cached_token_reporting': 'COMPLETE' if passed and all(r['cachedContentTokenCount'] is not None for r in state['records'][1:22:2]) else 'UNVERIFIED_OR_UNREPORTED',
        'economic_proof': 'PASSED_AT_CONFIGURED_PAID_RATES' if state['proof'] else 'NOT_RUN',
        'production_optimization_enabled': False, 'new_provider_http_attempts': ledger.attempts,
        'cumulative_provider_http_attempts': ledger.base['attempts'] + ledger.attempts,
        'charged_or_reserved_usd': str(Decimal(ledger.base['charged_or_reserved_usd']) + ledger.charged),
        'maximum_total_attempts': ledger.cfg['maximum_total_attempts'], 'spending_cap_usd': ledger.cfg['total_spend_ceiling_usd'],
        'account_billing_reconciliation': 'UNVERIFIED', 'stop_reason': state['stop_reason']}
    atomic(ROOT / 'run/result.json', result)
    text = '# Gemini economic calibration\n\n'
    text += 'INCEPTION — Functional staging: PASSED. Economic calibration: BLOCKED BY PROVIDER ACCOUNTING.\n\n'
    text += '| Measurement | Result |\n|---|---|\n' + '\n'.join(f'| {k} | {v} |' for k, v in result.items())
    text += '\n\n| Order | Operation | Route | Stream | HTTP | Count before | Prompt | Cached | Candidates | Thoughts | Total | Latency ms | TTFT ms | Quality | Error |\n|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|\n'
    for row in state['records']:
        names = ('order', 'operation', 'route', 'stream', 'http_status', 'countTokens', 'promptTokenCount',
            'cachedContentTokenCount', 'candidatesTokenCount', 'thoughtsTokenCount', 'totalTokenCount', 'latency_ms', 'ttft_ms', 'quality', 'error')
        text += '| ' + ' | '.join('UNREPORTED' if row[k] is None else str(row[k]) for k in names) + ' |\n'
    if state['repeatability']:
        text += '\nFive DIRECT observations: `' + json.dumps(state['repeatability']) + '`.\n'
    if state['proof']:
        text += '\n## Synthetic DEDUPLICATE pair\n\n| Measurement | Result |\n|---|---|\n'
        text += '\n'.join(f'| {k} | {v} |' for k, v in state['proof'].items()) + '\n'
    text += '\nNative counts are not normalized. Cached input is part of total prompt input and discounted once. Thinking tokens are priced with output once. Missing cache usage is retained as unknown; cost ranges are not invoices. Configurable paid-tier rates do not establish this key\'s billing tier. CountTokens reservations are retained pending billing evidence. No raw request/response, key, marketing claim or production optimization.\n'
    (ROOT / 'ECONOMIC_CALIBRATION_REPORT.md').write_text(text, encoding='utf-8')
    return result


def runtime():
    sys.path.insert(0, str(ROOT.parent / 'staging-inception-rc1'))
    import staging
    staging.verify_release()
    from siriusx_optimizer.runtime_config import RuntimeConfig
    os.environ['SIRIUSX_REGISTRY_PATH'] = str(ROOT / 'registry.json')
    os.environ['SIRIUSX_ALLOWED_ROUTES'] = json.dumps([['GEMINI', p.MODEL]])
    os.environ['SIRIUSX_PRIVACY_STATUS'] = 'ALLOWED'
    return RuntimeConfig.from_env().services()


def acquire_locks(locks):
    """Keep existing cross-profile exclusion; refuse inaccessible lock folders."""
    for name in PROFILES:
        lock = ROOT.parent / name / 'run.lock'
        try:
            fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except OSError:
            raise p.Stop('STAGING_LOCK_UNAVAILABLE') from None
        os.close(fd)
        locks.append(lock)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--prepare', action='store_true')
    args = parser.parse_args()
    logging.disable(logging.CRITICAL)
    locks, key, state, ledger = [], None, None, None
    try:
        runtime()
        cfg = config()
        ledger = Ledger(cfg, ROOT / 'run')
        ledger.admit(13, 13)
        path = ROOT / 'run/state.json'
        state = validate_state(json.loads(path.read_text())) if path.exists() else prepared()
        if not path.exists():
            ledger.save()
            atomic(path, state)
            report(state, ledger)
        if args.prepare:
            print(json.dumps({'count_preflights': 11, 'generation_calls': 11, 'proof_calls_reserved': 4,
                'real_requests': 0, 'maximum_new_reservation_usd': str(ledger.admit(13, 13))}))
            return 0
        if state != prepared() or ledger.attempts:
            raise p.Stop('HARNESS_FAILED')
        if not os.isatty(0):
            raise p.Stop('INTERACTIVE_INPUT_REQUIRED')
        acquire_locks(locks)
        print('READY FOR LOCAL KEY ENTRY. No provider calls made. Enter Gemini key only at the hidden prompt.', flush=True)
        key = getpass.getpass('Gemini staging API key (hidden): ')
        if not key or not key.isascii() or len(key) > 512 or any(c.isspace() for c in key):
            raise p.Stop('HARNESS_FAILED')
        async def execute():
            async with httpx.AsyncClient(timeout=cfg['timeout_seconds'], trust_env=False, follow_redirects=False) as client:
                await collect(client, cfg, ledger, state, key)
        asyncio.run(execute())
        atomic(ROOT / 'run/state.json', state)
        print(json.dumps(report(state, ledger)))
        return 0
    except (Exception, KeyboardInterrupt) as exc:
        reason = str(exc) if type(exc) is p.Stop else 'TIMEOUT' if isinstance(exc, asyncio.TimeoutError) else 'HARNESS_FAILED'
        if locks and ledger is not None and ledger.attempts:
            state['status'], state['stop_reason'] = 'STOPPED', reason
            atomic(ROOT / 'run/state.json', state)
            report(state, ledger)
        print('GEMINI_STAGING_STOPPED: ' + reason)
        return 2
    finally:
        key = None
        for lock in locks:
            lock.unlink(missing_ok=True)


if __name__ == '__main__':
    raise SystemExit(main())
