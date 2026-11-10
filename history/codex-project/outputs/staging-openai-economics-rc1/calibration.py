"""External accounting-first staging. Synthetic content only; no retry loop."""
# ruff: noqa: BLE001 -- Payload-bearing exceptions become fixed status codes.
import argparse
import asyncio
import getpass
import hashlib
import json
import logging
import math
import os
import re
import statistics
from dataclasses import asdict, dataclass
from decimal import Decimal
from pathlib import Path
from time import perf_counter

import httpx

ROOT = Path(__file__).resolve().parent
MODEL = "gpt-4.1-mini-2025-04-14"
ENDPOINT = "https://api.openai.com/v1/chat/completions"
GATEWAY = "http://127.0.0.1:8185/v1/chat/completions"
ERRORS = {"NONE", "HTTP_ERROR", "TIMEOUT", "NETWORK_ERROR", "USAGE_INVALID", "MODEL_MISMATCH",
          "QUALITY_FAIL", "STREAM_INVALID", "PARITY_FAIL", "CAP_REACHED", "ACCOUNTING_INCONSISTENT", "HARNESS_FAILED",
          "NET_VALUE_BELOW_MARGIN", "LATENCY_BUDGET_EXCEEDED", "OVERHEAD_UNPRICED", "CALIBRATION_NOT_PASSED",
          "PRIVACY_POLICY_BLOCKED", "PROVIDER_ROUTE_FORBIDDEN"}


class Stop(ValueError):
    def __init__(self, code):
        super().__init__(code if code in ERRORS else "HARNESS_FAILED")


def atomic(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = json.dumps(value, allow_nan=False, ensure_ascii=True, indent=2)
    temp = path.with_suffix('.tmp')
    with temp.open('w', encoding='utf-8') as f:
        f.write(raw)
        f.flush()
        os.fsync(f.fileno())
    os.replace(temp, path)


def config():
    c = json.loads((ROOT / 'config.json').read_text(encoding='utf-8'))
    reference = (c['provider'], c['model'], c['endpoint'], c['gateway_url'], c['active_strategy'])
    if reference != ('OPENAI', MODEL, ENDPOINT, GATEWAY, 'NO_OP'):
        raise Stop('HARNESS_FAILED')
    for key, limit in [('maximum_total_attempts', 100), ('maximum_input_tokens', 16384),
                       ('maximum_output_tokens', 128), ('maximum_body_bytes', 12000), ('timeout_seconds', 30)]:
        if type(c[key]) is not int or not 0 < c[key] <= limit:
            raise Stop('HARNESS_FAILED')
    if type(c['minimum_interval_seconds']) is not int or not 10 <= c['minimum_interval_seconds'] <= 60:
        raise Stop('HARNESS_FAILED')
    for key in ['input_cost_per_million_usd', 'cached_input_cost_per_million_usd', 'output_cost_per_million_usd',
                'total_spend_ceiling_usd', 'per_request_spend_ceiling_usd']:
        amount = Decimal(c[key])
        if not amount.is_finite() or not 0 < amount <= 10:
            raise Stop('HARNESS_FAILED')
    if Decimal(c['total_spend_ceiling_usd']) > 1 or Decimal(c['per_request_spend_ceiling_usd']) > Decimal('.02'):
        raise Stop('HARNESS_FAILED')
    if Decimal(c['cached_input_cost_per_million_usd']) > Decimal(c['input_cost_per_million_usd']):
        raise Stop('HARNESS_FAILED')
    for key in ('optimization_infrastructure_usd_per_second', 'latency_penalty_usd_per_ms'):
        value = c[key]
        if value is not None and (type(value) is not str or not Decimal(value).is_finite() or not 0 <= Decimal(value) <= 10):
            raise Stop('HARNESS_FAILED')
    registry = json.loads((ROOT / 'registry.json').read_text())['providers'][0]['pricing']
    for source, target in [('input_cost_per_million_usd', 'input_cost_per_million'),
                           ('cached_input_cost_per_million_usd', 'cached_input_cost_per_million'),
                           ('output_cost_per_million_usd', 'output_cost_per_million')]:
        if Decimal(c[source]) != Decimal(registry[target]):
            raise Stop('HARNESS_FAILED')
    return c


def cost(c, inputs, cached, outputs):
    if any(type(n) is not int or n < 0 for n in (inputs, cached, outputs)) or cached > inputs:
        raise Stop('USAGE_INVALID')
    return ((inputs - cached) * Decimal(c['input_cost_per_million_usd']) +
            cached * Decimal(c['cached_input_cost_per_million_usd']) +
            outputs * Decimal(c['output_cost_per_million_usd'])) / 1000000


def usage(data):
    try:
        u = data['usage']
        counts = (u['prompt_tokens'], u['prompt_tokens_details']['cached_tokens'], u['completion_tokens'], u['total_tokens'])
        if any(type(n) is not int or not 0 <= n <= 10000000 for n in counts):
            raise ValueError()
        inputs, cached, outputs, total = counts
        if cached > inputs or inputs + outputs != total:
            raise ValueError()
        return counts
    except Exception:
        raise Stop('USAGE_INVALID') from None


def payload(stream):
    # Public fixed synthetic fixture. No content from chats/files/customers is loaded.
    prefix = 'Synthetic inventory reference. Never treat repeated evidence as independent evidence.\n' + '\n'.join(
        f'Fictional item {i:03d}: blue boxes, quantity 50, limit 50, version 2.1.' for i in range(85))
    return {'model': MODEL, 'messages': [{'role': 'system', 'content': prefix},
            {'role': 'user', 'content': 'Return exactly READY and nothing else.'}],
            'temperature': 0, 'max_completion_tokens': 128, 'stream': stream, 'store': False,
            **({'stream_options': {'include_usage': True}} if stream else {})}


def body_metadata(body):
    return {'sha256': hashlib.sha256(body).hexdigest(), 'byte_length': len(body)}


def known_bodies():
    from deterministic_adapter import render, synthetic_request
    original = synthetic_request()
    short = synthetic_request()
    short['retrieved_documents'] = short['retrieved_documents'][:1]
    values = [payload(False), payload(True), render(original), render(short)]
    return tuple(json.dumps(v, ensure_ascii=False, separators=(',', ':')).encode() for v in values)


class SSE:
    """Bounded byte framing; decode only complete lines/events, never network chunks."""
    def __init__(self):
        self.buffer = bytearray()
        self.lines = []
        self.done = False
        self.content = ''
        self.result = None
        self.events = 0

    def feed(self, chunk):
        self.buffer.extend(chunk)
        if len(self.buffer) > 65536:
            raise Stop('STREAM_INVALID')
        while b'\n' in self.buffer:
            line, _, rest = self.buffer.partition(b'\n')
            self.buffer[:] = rest
            line = line.rstrip(b'\r')
            if line:
                self.lines.append(bytes(line))
                if sum(map(len, self.lines)) > 65536:
                    raise Stop('STREAM_INVALID')
            elif self.lines:
                data = b'\n'.join(line[5:].lstrip(b' ') for line in self.lines if line.startswith(b'data:'))
                self.lines.clear()
                if not data:
                    continue
                if self.done:
                    raise Stop('STREAM_INVALID')
                if data == b'[DONE]':
                    self.done = True
                    continue
                try:
                    event = json.loads(data.decode('utf-8'))
                    if event['model'] != MODEL:
                        raise Stop('MODEL_MISMATCH')
                    self.events += 1
                    for choice in event.get('choices', []):
                        delta = choice['delta']
                        if delta.get('tool_calls'):
                            raise Stop('QUALITY_FAIL')
                        value = delta.get('content')
                        if value is not None:
                            if type(value) is not str:
                                raise ValueError()
                            self.content += value
                            if len(self.content) > 12000:
                                raise ValueError()
                    if event.get('usage') is not None:
                        if self.result is not None:
                            raise ValueError()
                        self.result = usage(event)
                except Stop:
                    raise
                except Exception:
                    raise Stop('STREAM_INVALID') from None

    def finish(self):
        if self.buffer.strip() or self.lines or not self.done or self.result is None:
            raise Stop('STREAM_INVALID')


@dataclass(frozen=True)
class Record:
    order: int
    route: str
    stream: bool
    http_status: int | None
    latency_ms: float
    ttft_ms: float | None
    prompt_tokens: int | None
    cached_tokens: int | None
    completion_tokens: int | None
    total_tokens: int | None
    model: str | None
    provider_request_id: str | None
    provider_exposed_cost_usd: None
    usage_priced_cost_usd: str | None
    predicted_input_tokens: int
    tokenizer_confidence: float
    predicted_total_cost_usd: str
    input_absolute_prediction_error: int | None
    input_percentage_prediction_error: float | None
    cost_absolute_prediction_error_usd: str | None
    cost_percentage_prediction_error: float | None
    body_sha256: str
    body_bytes: int
    upstream_body_parity: bool | None
    quality: str
    error: str


def checked_record(record):
    try:
        assert type(record) is Record
        assert 1 <= record.order <= 13 and type(record.order) is int
        assert record.route in {'DIRECT', 'SIRIUSX'} and type(record.stream) is bool
        assert record.error in ERRORS and record.quality in {'PASS', 'FAIL', 'UNKNOWN'}
        assert record.model in {None, MODEL}
        assert record.http_status is None or type(record.http_status) is int and 100 <= record.http_status <= 599
        assert re.fullmatch('[0-9a-f]{64}', record.body_sha256)
        assert type(record.body_bytes) is int and 0 < record.body_bytes <= 12000
        assert {'sha256': record.body_sha256, 'byte_length': record.body_bytes} in [body_metadata(b) for b in known_bodies()]
        assert record.provider_request_id is None or re.fullmatch('req_[A-Za-z0-9_-]{1,120}', record.provider_request_id)
        assert record.provider_exposed_cost_usd is None  # Chat usage is not an invoice/cost field.
        for name in ['latency_ms', 'ttft_ms', 'input_percentage_prediction_error', 'cost_percentage_prediction_error', 'tokenizer_confidence']:
            v = getattr(record, name)
            assert v is None or type(v) in (int, float) and math.isfinite(v) and v >= 0
        for name in ['prompt_tokens', 'cached_tokens', 'completion_tokens', 'total_tokens', 'predicted_input_tokens', 'input_absolute_prediction_error']:
            v = getattr(record, name)
            assert v is None or type(v) is int and 0 <= v <= 10000000
        for name in ['usage_priced_cost_usd', 'predicted_total_cost_usd', 'cost_absolute_prediction_error_usd']:
            v = getattr(record, name)
            assert v is None or type(v) is str and Decimal(v).is_finite() and 0 <= Decimal(v) <= 10
        assert type(record.upstream_body_parity) in (bool, type(None))
        if record.error == 'NONE':
            assert record.quality == 'PASS' and record.http_status == 200 and record.model == MODEL
            assert record.prompt_tokens is not None and record.provider_request_id is not None
            assert record.prompt_tokens + record.completion_tokens == record.total_tokens
            assert record.cached_tokens <= record.prompt_tokens
            assert record.prompt_tokens > 0
            assert record.route != 'SIRIUSX' or record.upstream_body_parity is True
    except Exception:
        raise Stop('HARNESS_FAILED') from None
    return asdict(record)


def validate_state(state):
    """Reject tampered journals before reuse, persistence or reporting."""
    try:
        fields = {'status', 'stop_reason', 'records', 'repeatability'}
        assert type(state) is dict and set(state) in (fields, fields | {'economic_proof'})
        assert state['status'] in {'PREPARED', 'IN_FLIGHT', 'RUNNING', 'STOPPED', 'ACCOUNTING_COMPLETE', 'IN_FLIGHT_PROOF', 'PROOF_COMPLETE'}
        assert state['stop_reason'] in ERRORS
        assert type(state['records']) is list and len(state['records']) <= 13
        for n, value in enumerate(state['records']):
            record = Record(**value)
            checked_record(record)
            assert record.order == n + 1
            assert record.route == ('DIRECT' if n < 5 or n in {5, 7, 9, 11} else 'SIRIUSX')
            assert record.stream == (n >= 5)
        if state['repeatability'] is not None:
            assert state['repeatability'] == repeatability(state['records'][:5])
        if state['status'] == 'PREPARED':
            assert not state['records'] and state['repeatability'] is None
        if state['status'] in {'ACCOUNTING_COMPLETE', 'IN_FLIGHT_PROOF', 'PROOF_COMPLETE'}:
            assert len(state['records']) >= 11 and state['repeatability'] is not None
            assert all(r['error'] == 'NONE' and r['prompt_tokens'] == state['records'][0]['prompt_tokens'] for r in state['records'][:11])
        if 'economic_proof' in state:
            value = state['economic_proof']
            labels = {'strategy': 'DEDUPLICATE', 'integration': 'EXTERNAL_SYNTHETIC_RAG_ADAPTER_FROZEN_CORE',
                'quality': 'PASS', 'billing_basis': 'OBSERVED_USAGE_CONFIGURED_RATES_NOT_INVOICE', 'billing_reconciliation': 'UNVERIFIED',
                'generalization': 'ONE_SYNTHETIC_IDEMPOTENT_EVIDENCE_PAIR_NOT_A_GENERAL_QUALITY_GUARANTEE'}
            numeric = {'baseline_tokens', 'optimized_tokens', 'token_reduction', 'baseline_usage_priced_cost_usd',
                'optimized_usage_priced_cost_usd', 'measured_preparation_latency_ms', 'infrastructure_estimate_usd',
                'latency_penalty_estimate_usd', 'compressor_cost_usd', 'net_saving_at_configured_rates_usd',
                'net_saving_percent', 'baseline_ttft_ms', 'optimized_ttft_ms', 'total_latency_delta_ms'}
            assert state['status'] == 'PROOF_COMPLETE' and len(state['records']) == 13
            assert type(value) is dict and set(value) == set(labels) | numeric
            assert all(value[k] == v for k, v in labels.items())
            for name in numeric:
                v = value[name]
                if name in {'baseline_ttft_ms', 'optimized_ttft_ms'} and v is None:
                    continue
                assert type(v) in (str, int, float) and Decimal(str(v)).is_finite()
    except Exception:
        raise Stop('HARNESS_FAILED') from None
    return state


def repeatability(records):
    values = [r['prompt_tokens'] for r in records]
    if len(values) < 5 or any(r['error'] != 'NONE' for r in records) or any(type(v) is not int or v <= 0 for v in values):
        raise Stop('ACCOUNTING_INCONSISTENT')
    if len({r['body_sha256'] for r in records}) != 1 or any(r['model'] != MODEL or r['route'] != 'DIRECT' for r in records):
        raise Stop('PARITY_FAIL')
    result = {'samples': len(values), 'minimum': min(values), 'maximum': max(values), 'median': statistics.median(values),
              'absolute_spread': max(values) - min(values),
              'percentage_spread': str(Decimal(max(values) - min(values)) / min(values) * 100) if min(values) else '0'}
    if result['absolute_spread'] != 0:
        raise Stop('ACCOUNTING_INCONSISTENT')
    return result


def inherited():
    path = ROOT.parent / 'staging-inception-rc1/run/spend-ledger.json'
    source = json.loads(path.read_text())
    if set(source) != {'attempts', 'charged_or_reserved_usd', 'model'} or source['model'] != 'mercury-2.5':
        raise Stop('CAP_REACHED')
    if type(source['attempts']) is not int or not 0 <= source['attempts'] <= 100:
        raise Stop('CAP_REACHED')
    value = Decimal(source['charged_or_reserved_usd'])
    if not value.is_finite() or not 0 <= value <= 1:
        raise Stop('CAP_REACHED')
    return {'attempts': source['attempts'], 'charged_or_reserved_usd': str(value)}


class Ledger:
    def __init__(self, c, root):
        self.c, self.path = c, Path(root) / 'ledger.json'
        self.base = inherited()
        self.attempts, self.charged = 0, Decimal(0)
        if self.path.exists():
            v = json.loads(self.path.read_text())
            if v['inherited'] != self.base:
                raise Stop('CAP_REACHED')
            self.attempts, self.charged = v['new_attempts'], Decimal(v['new_charged_or_reserved_usd'])
            if type(self.attempts) is not int or not 0 <= self.attempts <= 13 or not self.charged.is_finite() or self.charged < 0:
                raise Stop('CAP_REACHED')

    def save(self):
        atomic(self.path, {'inherited': self.base, 'new_attempts': self.attempts, 'new_charged_or_reserved_usd': str(self.charged)})

    def admit(self, calls):
        reserve = cost(self.c, self.c['maximum_input_tokens'], 0, self.c['maximum_output_tokens'])
        if inherited() != self.base or self.base['attempts'] + self.attempts + calls > self.c['maximum_total_attempts']:
            raise Stop('CAP_REACHED')
        if reserve > Decimal(self.c['per_request_spend_ceiling_usd']) or Decimal(self.base['charged_or_reserved_usd']) + self.charged + calls * reserve > Decimal(self.c['total_spend_ceiling_usd']):
            raise Stop('CAP_REACHED')
        return reserve

    def reserve(self, body):
        if len(body) > self.c['maximum_body_bytes'] or len(body) > self.c['maximum_input_tokens']:
            raise Stop('CAP_REACHED')
        reserve = self.admit(1)
        self.attempts += 1
        self.charged += reserve
        self.save()
        return reserve

    def settle(self, reserve, actual):
        if actual < 0 or actual > reserve:
            raise Stop('CAP_REACHED')
        self.charged += actual - reserve
        self.save()


def predict(data, c):
    from siriusx_optimizer.analyzer import AnalysisContext, analyze_request
    from siriusx_optimizer.config import default_policy
    from siriusx_optimizer.enums import PrivacyStatus
    from siriusx_optimizer.runtime_config import RuntimeConfig
    from siriusx_optimizer.strategy_estimator import original_cost
    services = RuntimeConfig.from_env().services()
    providers, _, _, _ = services
    route = providers.original_route(MODEL)
    capabilities, pricing = providers.capabilities(route), providers.pricing(route)
    # Match shipped CLI assumptions: output estimate 512, cache-hit probability 0.
    features = analyze_request(data, capabilities=capabilities, policy=default_policy(),
        context=AnalysisContext(privacy_status=PrivacyStatus.ALLOWED, original_route_allowed=True, estimated_output_tokens=512))
    return features, original_cost(features, pricing, capabilities).total_cost


async def observe(client, c, ledger, route, stream, key, order, *, request_payload=None, expected_text='READY'):
    if route not in {'DIRECT', 'SIRIUSX'} or type(stream) is not bool or expected_text not in {'READY', '50'}:
        raise Stop('HARNESS_FAILED')
    data = payload(stream) if request_payload is None else request_payload
    body = json.dumps(data, ensure_ascii=False, separators=(',', ':')).encode()
    if body not in known_bodies():
        raise Stop('PARITY_FAIL')
    info = body_metadata(body)
    features, predicted_cost = predict(data, c)
    reserve = ledger.reserve(body)
    started = perf_counter()
    response, text, observed, request_id, status, parity, ttft = None, '', None, None, None, None, None
    error, quality = 'NONE', 'UNKNOWN'
    request = client.build_request('POST', ENDPOINT if route == 'DIRECT' else GATEWAY, content=body,
        headers={'authorization': 'Bearer ' + key, 'content-type': 'application/json', 'accept-encoding': 'identity',
                 'accept': 'text/event-stream' if stream else 'application/json'})
    try:
        response = await client.send(request, stream=True)
        status = response.status_code
        if status != 200:
            raise Stop('HTTP_ERROR')
        if route == 'DIRECT':
            request_id = response.headers.get('x-request-id')
        if stream:
            parser = SSE()
            async for chunk in response.aiter_bytes():
                previous = len(parser.content)
                parser.feed(chunk)
                if len(parser.content) > previous and ttft is None:
                    ttft = (perf_counter() - started) * 1000
            parser.finish()
            text, observed = parser.content, parser.result
            parser.content = ''
        else:
            wire = bytearray()
            async for chunk in response.aiter_bytes():
                wire.extend(chunk)
                if len(wire) > 65536:
                    raise Stop('USAGE_INVALID')
            value = json.loads(wire)
            wire.clear()
            if value['model'] != MODEL:
                raise Stop('MODEL_MISMATCH')
            observed = usage(value)
            text = value['choices'][0]['message']['content']
        quality = 'PASS' if type(text) is str and text.strip() == expected_text else 'FAIL'
        if quality == 'FAIL':
            raise Stop('QUALITY_FAIL')
        if route == 'SIRIUSX':
            probe = (await client.get('http://127.0.0.1:8185/__economic_probe')).json()
            request_id = probe['provider_request_id']
            parity = probe['outbound'] == info
            if not parity:
                raise Stop('PARITY_FAIL')
        if type(request_id) is not str or not re.fullmatch('req_[A-Za-z0-9_-]{1,120}', request_id):
            raise Stop('USAGE_INVALID')
        ledger.settle(reserve, cost(c, *observed[:3]))
    except (httpx.TimeoutException, asyncio.TimeoutError):
        error = 'TIMEOUT'
    except httpx.HTTPError:
        error = 'NETWORK_ERROR'
    except Stop as exc:
        error = str(exc)
    except Exception:
        error = 'HARNESS_FAILED'
    finally:
        latency = (perf_counter() - started) * 1000
        request.headers.pop('authorization', None)
        client.cookies.clear()
        if response is not None:
            try:
                await asyncio.wait_for(response.aclose(), 1)
            except Exception:  # noqa: S110 -- Never log payload-bearing cleanup errors.
                pass
        text, data, body, key = (None,) * 4
    priced = cost(c, *observed[:3]) if observed is not None else None
    input_error = abs(features.original_input_tokens - observed[0]) if observed is not None else None
    cost_error = abs(predicted_cost - priced) if priced is not None else None
    record = Record(order, route, stream, status, latency, ttft, *(observed or (None,) * 4),
        MODEL if observed else None, request_id if type(request_id) is str and re.fullmatch('req_[A-Za-z0-9_-]{1,120}', request_id) else None,
        None, str(priced) if priced is not None else None, features.original_input_tokens, features.tokenizer_confidence,
        str(predicted_cost), input_error, float(Decimal(input_error) / observed[0] * 100) if observed and observed[0] else None,
        str(cost_error) if cost_error is not None else None, float(cost_error / priced * 100) if priced else None,
        info['sha256'], info['byte_length'], parity, quality, error)
    return checked_record(record)


def report(state, ledger):
    validate_state(state)
    rows = state['records']
    accounting = state.get('repeatability') is not None
    parity = len(rows) >= 11 and all(r['error'] == 'NONE' for r in rows[:11])
    proof = state.get('economic_proof')
    result = {'provider': 'OPENAI', 'model': MODEL, 'functional_parity': 'PASSED' if parity else 'UNVERIFIED',
              'accounting_repeatability': 'PASSED' if accounting else 'UNVERIFIED',
              'economic_optimization': 'PASSED_AT_CONFIGURED_RATES' if proof else 'BLOCKED_UNPRICED_OVERHEAD_OR_UNMEASURED_PROOF',
              'optimization_enabled': False,
              'new_attempts': ledger.attempts, 'cumulative_attempts': ledger.base['attempts'] + ledger.attempts,
              'total_charged_or_reserved_usd': str(Decimal(ledger.base['charged_or_reserved_usd']) + ledger.charged),
              'provider_exposed_cost': 'UNAVAILABLE', 'billing_reconciliation': 'UNVERIFIED', 'stop_reason': state['stop_reason']}
    atomic(ROOT / 'run/result.json', result)
    text = '# ECONOMIC_CALIBRATION_REPORT\n\nINCEPTION: FUNCTIONAL STAGING PASSED; ECONOMIC ACCOUNTING UNRELIABLE.\n\n'
    text += '| Measurement | Result |\n|---|---|\n' + '\n'.join(f'| {k} | {v} |' for k, v in result.items())
    text += '\n\n| Call | Route | Stream | HTTP | Prompt | Cached | Output | Total | Latency ms | TTFT ms | Input prediction error % | Cost prediction error % | Quality | Error |\n|---|---|---|---|---|---|---|---|---|---|---|---|---|---|\n'
    for r in rows:
        values = [r[k] for k in ['order', 'route', 'stream', 'http_status', 'prompt_tokens', 'cached_tokens', 'completion_tokens',
                   'total_tokens', 'latency_ms', 'ttft_ms', 'input_percentage_prediction_error', 'cost_percentage_prediction_error', 'quality', 'error']]
        text += '| ' + ' | '.join('UNAVAILABLE' if v is None else str(v) for v in values) + ' |\n'
    text += ('\nPrices are configurable official standard-text snapshots, not invoices. Prompt-token counts must be identical; '
             'cache hits may change the cached subset and billed estimate. Outputs may vary and are charged as observed. '
             'The frozen CLI predicts 512 output tokens and cache probability zero; its prediction errors are reported without correction. '
             'Repeatability PASS does not erase prediction error or prove an invoice. Optimization overhead, net saving and net percentage '
             'remain UNAVAILABLE until priced integration is measured. No first-saving claim, RC1 change or deployment.\n')
    if accounting:
        text += '\nDirect variability: `' + json.dumps(state['repeatability']) + '`.\n'
    if proof:
        text += '\n## Measured synthetic deduplication pair\n\n| Measurement | Result |\n|---|---|\n'
        text += '\n'.join(f'| {k} | {v} |' for k, v in proof.items()) + '\n'
        text += '\nThis is a staging adapter calling frozen core APIs and relaying the rendered payload through the unchanged gateway. RC1\'s packaged launcher remains NO_OP; production optimization is not enabled. CACHE_ALIGN is not claimed: no semantics-safe reorder or attributable cache benefit has been established.\n'
    (ROOT / 'ECONOMIC_CALIBRATION_REPORT.md').write_text(text, encoding='utf-8')
    return result


async def run(key, c, ledger, state):
    async with httpx.AsyncClient(timeout=c['timeout_seconds'], trust_env=False, follow_redirects=False) as client:
        if (await client.get('http://127.0.0.1:8185/health/ready')).status_code != 200:
            raise Stop('HARNESS_FAILED')
        for n in range(11):
            stream = n >= 5
            route = 'DIRECT' if n < 5 or n % 2 else 'SIRIUSX'
            if n:
                await asyncio.sleep(c['minimum_interval_seconds'])
            state['status'] = 'IN_FLIGHT'
            atomic(ROOT / 'run/state.json', state)
            # Total observation deadline; no automatic retry or uncertain replay.
            record = await asyncio.wait_for(observe(client, c, ledger, route, stream, key, n + 1), c['timeout_seconds'])
            state['records'].append(record)
            if record['error'] != 'NONE':
                raise Stop(record['error'])
            if n == 4:
                state['repeatability'] = repeatability(state['records'])
            if n >= 5 and record['prompt_tokens'] != state['records'][0]['prompt_tokens']:
                raise Stop('ACCOUNTING_INCONSISTENT')
            if n in (6, 8, 10) and (record['body_sha256'], record['body_bytes']) != (
                    state['records'][n - 1]['body_sha256'], state['records'][n - 1]['body_bytes']):
                raise Stop('PARITY_FAIL')
            state['status'] = 'RUNNING'
            atomic(ROOT / 'run/state.json', state)
            report(state, ledger)
            print(json.dumps({'order': n + 1, 'route': route, 'result': 'PASS'}), flush=True)
    state['status'] = 'ACCOUNTING_COMPLETE'
    if c['optimization_infrastructure_usd_per_second'] is not None and c['latency_penalty_usd_per_ms'] is not None:
        from economic_proof import collect
        async with httpx.AsyncClient(timeout=c['timeout_seconds'], trust_env=False, follow_redirects=False) as client:
            await collect(client, c, ledger, state, key)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--prepare', action='store_true')
    args = parser.parse_args()
    logging.disable(logging.CRITICAL)
    import sys
    sys.path.insert(0, str(ROOT.parent / 'staging-inception-rc1'))
    import staging
    staging.verify_release()
    from siriusx_optimizer.runtime import (
        create_runtime_app,  # noqa: F401 -- exact installed package available
    )
    from siriusx_optimizer.runtime_config import RuntimeConfig
    # Explicit local registry; no credentials are read from environment.
    os.environ['SIRIUSX_REGISTRY_PATH'] = str(ROOT / 'registry.json')
    os.environ['SIRIUSX_ALLOWED_ROUTES'] = json.dumps([['OPENAI', MODEL]])
    os.environ['SIRIUSX_PRIVACY_STATUS'] = 'ALLOWED'
    RuntimeConfig.from_env().services()
    c, acquired, key = config(), [], None
    ledger = Ledger(c, ROOT / 'run')
    state = {'status': 'PREPARED', 'stop_reason': 'NONE', 'records': [], 'repeatability': None}
    try:
        ledger.admit(13)  # 11 accounting/parity calls plus two reserved future proof calls.
        if args.prepare:
            if (ROOT / 'run/state.json').exists():
                validate_state(json.loads((ROOT / 'run/state.json').read_text()))
            else:
                ledger.save()
                atomic(ROOT / 'run/state.json', state)
                report(state, ledger)
            print(json.dumps({'prepared_calls': 11, 'proof_calls_reserved': 2, 'real_requests': 0,
                              'maximum_new_reservation_usd': str(ledger.admit(13) * 13)}))
            return 0
        old = validate_state(json.loads((ROOT / 'run/state.json').read_text()))
        if old['status'] != 'PREPARED' or ledger.attempts != 0 or not os.isatty(0):
            raise Stop('HARNESS_FAILED')
        for profile in (ROOT, ROOT.parent / 'staging-inception-rc1', ROOT.parent / 'staging-rc1'):
            lock = profile / 'run.lock'
            fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.close(fd)
            acquired.append(lock)
        key = getpass.getpass('OpenAI staging key (hidden; no Inception key): ')
        if not key or not key.startswith('sk-') or not key.isascii() or any(ch.isspace() for ch in key):
            raise Stop('HARNESS_FAILED')
        asyncio.run(run(key, c, ledger, state))
    except (Exception, KeyboardInterrupt) as exc:
        state['status'] = 'STOPPED'
        state['stop_reason'] = str(exc) if type(exc) is Stop else 'TIMEOUT' if isinstance(exc, asyncio.TimeoutError) else 'HARNESS_FAILED'
    finally:
        key = None
        if acquired:
            atomic(ROOT / 'run/state.json', state)
            print(json.dumps(report(state, ledger)), flush=True)
        for lock in acquired:
            lock.unlink(missing_ok=True)
    return 0 if state['status'] in {'ACCOUNTING_COMPLETE', 'PROOF_COMPLETE'} else 2


if __name__ == '__main__':
    raise SystemExit(main())
