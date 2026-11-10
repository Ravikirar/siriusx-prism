"""Budgeted synthetic-only DEDUPLICATE study. No retries, raw logs or RC1 edits."""
# ruff: noqa: BLE001 -- Convert external failures into fixed, content-free codes.
import argparse
import asyncio
import getpass
import json
import logging
import math
import os
import statistics
import tracemalloc
from decimal import Decimal
from pathlib import Path
from time import perf_counter, process_time
from uuid import uuid4

import dedup_corpus as f
import gemini_calibration as calibration
import gemini_protocol as p
import httpx

ROOT = Path(__file__).resolve().parent
GATEWAY = 'http://127.0.0.1:8189/v1/chat/completions'
PROBE = 'http://127.0.0.1:8189/__gemini_probe'
PARENT = ROOT.parent / 'staging-gemini-economics-rc1'
CODES = p.CODES | {'CACHE_CONTAMINATION', 'JOURNAL_NOT_REPLAYABLE'}
FIELDS = {'order', 'case', 'operation', 'route', 'http_status', 'error', 'latency_ms', 'ttft_ms',
    'countTokens', 'promptTokenCount', 'cachedContentTokenCount', 'candidatesTokenCount', 'thoughtsTokenCount',
    'totalTokenCount', 'modelVersion', 'quality', 'native_body_sha256', 'native_body_byte_length',
    'upstream_body_parity', 'adapter_prepare_latency_ms'}


class Stop(ValueError):
    def __init__(self, code):
        super().__init__(code if code in CODES else 'HARNESS_FAILED')


def load(name):
    return json.loads((ROOT / name).read_text(encoding='utf-8'))


def config():
    cfg = load('economic_profile.json')
    assert cfg['maximum_total_attempts'] in (113, 145)
    assert cfg['total_spend_ceiling_usd'] == '1.00' and cfg['per_request_spend_ceiling_usd'] == '0.02'
    assert cfg['timeout_seconds'] == 30 and cfg['minimum_interval_seconds'] == 12
    assert cfg['maximum_input_tokens'] == 72000 and cfg['maximum_output_tokens'] == 512
    assert cfg['maximum_body_bytes'] == 900000 and cfg['active_strategy'] == 'DEDUPLICATE'
    assert cfg['input_cost_per_million_usd'] == '0.25' and cfg['output_cost_per_million_usd'] == '1.50'
    assert cfg['count_request_reservation_usd'] == '0.001'
    assert cfg['reference_compute']['cpu_usd_per_vcpu_second'] == '0.000024'
    assert cfg['reference_compute']['memory_usd_per_gib_second'] == '0.0000025'
    assert cfg['reference_compute']['vcpu'] == 1 and cfg['reference_compute']['gib'] == 2
    assert cfg['reference_compute']['request_fee_usd'] == '0.0000004'
    assert cfg['latency_sensitivity_usd_per_second'] == ['0', '0.001', '0.01', '0.10']
    return cfg


def parent():
    cfg = calibration.config()
    state = calibration.validate_state(json.loads((PARENT / 'run/state.json').read_text()))
    ledger = calibration.Ledger(cfg, PARENT / 'run')
    if state['status'] != 'ACCOUNTING_COMPLETE' or ledger.attempts != 22 or len(state['records']) != 22:
        raise Stop('CALIBRATION_NOT_PASSED')
    if any(r['error'] != 'NONE' for r in state['records']):
        raise Stop('CALIBRATION_NOT_PASSED')
    return {'attempts': ledger.base['attempts'] + ledger.attempts,
            'charged_or_reserved_usd': str(Decimal(ledger.base['charged_or_reserved_usd']) + ledger.charged)}


class Ledger:
    def __init__(self, cfg, path=None):
        self.cfg, self.path = cfg, Path(path or ROOT / 'run/ledger.json')
        self.base = parent()
        self.attempts, self.charged = 0, Decimal(0)
        if self.path.exists():
            v = json.loads(self.path.read_text())
            if set(v) != {'inherited', 'new_attempts', 'new_charged_or_reserved_usd'} or v['inherited'] != self.base:
                raise Stop('CAP_REACHED')
            if type(v['new_attempts']) is not int or not 0 <= v['new_attempts'] <= 36:
                raise Stop('CAP_REACHED')
            self.attempts, self.charged = v['new_attempts'], Decimal(v['new_charged_or_reserved_usd'])
            if not self.charged.is_finite() or self.charged < 0:
                raise Stop('CAP_REACHED')

    def save(self):
        calibration.atomic(self.path, {'inherited': self.base, 'new_attempts': self.attempts,
            'new_charged_or_reserved_usd': str(self.charged)})

    def generation_reserve(self):
        return (self.cfg['maximum_input_tokens'] * Decimal(self.cfg['input_cost_per_million_usd']) +
            self.cfg['maximum_output_tokens'] * Decimal(self.cfg['output_cost_per_million_usd'])) / 1000000

    def admit(self, count_calls, generation_calls):
        money = count_calls * Decimal(self.cfg['count_request_reservation_usd']) + generation_calls * self.generation_reserve()
        if parent() != self.base or self.base['attempts'] + self.attempts + count_calls + generation_calls > self.cfg['maximum_total_attempts']:
            raise Stop('CAP_REACHED')
        if self.generation_reserve() > Decimal('.02') or Decimal(self.base['charged_or_reserved_usd']) + self.charged + money > Decimal(1):
            raise Stop('CAP_REACHED')
        return money

    def reserve(self, operation):
        self.admit(int(operation == 'COUNT'), int(operation == 'GENERATE'))
        reserve = Decimal(self.cfg['count_request_reservation_usd']) if operation == 'COUNT' else self.generation_reserve()
        self.attempts += 1
        self.charged += reserve
        self.save()  # fsync intent before any provider dispatch
        return reserve

    def settle(self, reserve, counts):
        # Under missing-cache uncertainty retain the configured uncached upper
        # cost, independently from conditional provider-saving calculations.
        upper = configured_cost(counts, self.cfg)
        if not 0 <= upper <= reserve:
            raise Stop('CAP_REACHED')
        self.charged += upper - reserve
        self.save()


def compute_rate(cfg):
    r = cfg['reference_compute']
    return Decimal(r['cpu_usd_per_vcpu_second']) * r['vcpu'] + Decimal(r['memory_usd_per_gib_second']) * r['gib']


def configured_cost(counts, cfg):
    return (counts['promptTokenCount'] * Decimal(cfg['input_cost_per_million_usd']) +
        (counts['candidatesTokenCount'] + (counts['thoughtsTokenCount'] or 0)) * Decimal(cfg['output_cost_per_million_usd'])) / 1000000


def checked_record(value, manifest):
    try:
        assert type(value) is dict and set(value) == FIELDS
        assert type(value['order']) is int and 1 <= value['order'] <= 36
        assert value['case'] in manifest['cases'] and value['operation'] in {'COUNT', 'GENERATE'}
        assert value['route'] in {'DIRECT', 'SIRIUSX'} and value['error'] in CODES
        assert value['quality'] in {'UNKNOWN', 'PASS', 'FAIL', 'NOT_APPLICABLE'}
        assert value['http_status'] is None or type(value['http_status']) is int and 100 <= value['http_status'] <= 599
        for k in ('latency_ms', 'ttft_ms', 'adapter_prepare_latency_ms'):
            assert value[k] is None or type(value[k]) in (int, float) and math.isfinite(value[k]) and 0 <= value[k] <= 60000
        for k in ('countTokens', 'promptTokenCount', 'cachedContentTokenCount', 'candidatesTokenCount', 'thoughtsTokenCount', 'totalTokenCount'):
            assert value[k] is None or type(value[k]) is int and 0 <= value[k] <= 10000000
        assert value['modelVersion'] is None or p.model_id(value['modelVersion'])
        original, _ = f.fixture(value['case'], manifest['nonces'][value['case']])
        known = [p.metadata(p.encode(f.native(f.render(r)))) for r in (original, f.distinct(original))]
        assert {'sha256': value['native_body_sha256'], 'byte_length': value['native_body_byte_length']} in known
        assert value['upstream_body_parity'] in (None, True, False)
        return value
    except Exception:
        raise Stop('HARNESS_FAILED') from None


async def observe(client, cfg, ledger, manifest, key, *, case, route, operation, chat, order, count=None):
    native = f.allowed_body(chat, manifest)
    value = dict.fromkeys(FIELDS)
    value.update(order=order, case=case, route=route, operation=operation, error='NONE', countTokens=count,
                 quality='NOT_APPLICABLE' if operation == 'COUNT' else 'UNKNOWN')
    meta = p.metadata(native)
    value.update(native_body_sha256=meta['sha256'], native_body_byte_length=meta['byte_length'])
    if max(len(chat), len(native)) > cfg['maximum_body_bytes']:
        raise Stop('CAP_REACHED')
    reserve = ledger.reserve(operation)
    if operation == 'COUNT':
        body = p.encode({'generateContentRequest': {'model': 'models/' + p.MODEL, **json.loads(native)}})
        url, auth = p.COUNT, {'x-goog-api-key': key}
    elif route == 'DIRECT':
        body, url, auth = native, p.STREAM, {'x-goog-api-key': key}
    else:
        body, url, auth = chat, GATEWAY, {'authorization': 'Bearer ' + key}
    request = client.build_request('POST', url, content=body,
        headers={'content-type': 'application/json', 'accept': 'text/event-stream' if operation == 'GENERATE' else 'application/json',
                 'accept-encoding': 'identity', **auth})
    started, response, parser = perf_counter(), None, None
    try:
        response = await client.send(request, stream=True)
        value['http_status'] = response.status_code
        if response.status_code != 200:
            raise Stop('HTTP_ERROR')
        if operation == 'COUNT':
            raw = bytearray()
            async for chunk in response.aiter_bytes():
                raw.extend(chunk)
                if len(raw) > 65536:
                    raise Stop('USAGE_INVALID')
            data = json.loads(raw)
            value['countTokens'] = p.integer(data['totalTokens'], zero=False)
            if value['countTokens'] > cfg['maximum_input_tokens']:
                raise Stop('CAP_REACHED')
            raw, data = None, None
        else:
            parser = p.SSE()
            async for chunk in response.aiter_bytes():
                before = len(parser.text)
                parser.feed(chunk)
                if len(parser.text) > before and value['ttft_ms'] is None:
                    value['ttft_ms'] = (perf_counter() - started) * 1000
            parser.finish()
            value.update(parser.counts)
            value['modelVersion'] = parser.model
            value['quality'] = 'PASS' if f.output_quality(parser.text) else 'FAIL'
            if value['quality'] != 'PASS':
                raise Stop('QUALITY_FAIL')
            if value['promptTokenCount'] != count:
                raise Stop('ACCOUNTING_INCONSISTENT')
            if value['cachedContentTokenCount'] is not None and value['cachedContentTokenCount'] > 0:
                raise Stop('CACHE_CONTAMINATION')
            if value['candidatesTokenCount'] + (value['thoughtsTokenCount'] or 0) > cfg['maximum_output_tokens']:
                raise Stop('CAP_REACHED')
            if route == 'SIRIUSX':
                probe = (await client.get(PROBE)).json()
                value['upstream_body_parity'] = probe['native_body'] == meta and probe['chat_body'] == p.metadata(chat)
                value['adapter_prepare_latency_ms'] = probe['adapter_prepare_latency_ms']
                if not value['upstream_body_parity']:
                    raise Stop('PARITY_FAIL')
            ledger.settle(reserve, value)
    except (httpx.TimeoutException, asyncio.TimeoutError):
        value['error'] = 'TIMEOUT'
    except httpx.HTTPError:
        value['error'] = 'NETWORK_ERROR'
    except (p.Stop, Stop) as exc:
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
        key, auth, body, native, chat, response = (None,) * 6
    return checked_record(value, manifest)


def percentile(values, q):
    return sorted(values)[max(0, math.ceil(q * len(values)) - 1)]


def benchmark(original, ctx, repeats=31):
    walls, cpus = [], []
    for _ in range(repeats):
        transformed, values = f.transform(original, ctx)
        walls.append(values['transform_wall_ms'])
        cpus.append(values['transform_cpu_ms'])
        del transformed
    tracemalloc.start()
    base, _ = tracemalloc.get_traced_memory()
    transformed, _ = f.transform(original, ctx)
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    del transformed
    return {'samples': repeats, 'wall_median_ms': statistics.median(walls), 'wall_p95_ms': percentile(walls, .95),
        'cpu_median_ms': statistics.median(cpus), 'cpu_p95_ms': percentile(cpus, .95),
        'peak_incremental_python_allocations_bytes': max(0, peak - base), 'memory_measurement': 'TRACEMALLOC_NOT_RSS',
        'context_units_inspected': len(original['retrieved_documents']), 'bytes_processed': len(p.encode(original)),
        'input_tokens_estimated': ctx.features.original_input_tokens, 'tokenizer_exact': False,
        'tokenizer_confidence': ctx.features.tokenizer_confidence}


def summarize(baseline, optimized, transformation, bench, cfg):
    if any(r['error'] != 'NONE' or r['quality'] != 'PASS' for r in (baseline, optimized)):
        raise Stop('QUALITY_FAIL')
    if baseline['modelVersion'] != optimized['modelVersion'] or optimized['promptTokenCount'] >= baseline['promptTokenCount']:
        raise Stop('ACCOUNTING_INCONSISTENT')
    before, after = configured_cost(baseline, cfg), configured_cost(optimized, cfg)
    gross = before - after
    if gross <= 0:
        raise Stop('NET_VALUE_BELOW_MARGIN')
    preparation = Decimal(str(transformation['pipeline_wall_ms']))
    gateway = Decimal(str(optimized['adapter_prepare_latency_ms']))
    # Conservative warm marginal reference: charge full 1-vCPU/2-GiB active
    # time, round upward to 100ms, plus one request fee. Never generation time.
    active = preparation / 1000 + gateway / 1000
    charged_seconds = max(Decimal('.1'), (active * 10).to_integral_value(rounding='ROUND_CEILING') / 10)
    execution = charged_seconds * compute_rate(cfg) + Decimal(cfg['reference_compute']['request_fee_usd'])
    delta = Decimal(str(optimized['latency_ms'])) - Decimal(str(baseline['latency_ms'])) + preparation
    added = max(Decimal(0), delta) / 1000
    result = {'case': baseline['case'], 'strategy': 'DEDUPLICATE', 'quality': 'PASS',
        'original_input_tokens': baseline['promptTokenCount'], 'forwarded_input_tokens': optimized['promptTokenCount'],
        'tokens_removed': baseline['promptTokenCount'] - optimized['promptTokenCount'],
        'token_reduction_percent': str(Decimal(baseline['promptTokenCount'] - optimized['promptTokenCount']) / baseline['promptTokenCount'] * 100),
        'baseline_provider_cost_usd': str(before), 'optimized_provider_cost_usd': str(after),
        'provider_gross_saving_usd': str(gross), 'provider_gross_saving_percent': str(gross / before * 100),
        'provider_gross_saving_status': 'VERIFIED_USAGE_AT_CONFIGURED_UNCACHED_RATES_NOT_INVOICE',
        'execution_cost_usd': str(execution), 'execution_cost_status': 'MODELLED_REFERENCE_WARM_MARGINAL',
        'net_saving_status': 'MODELLED_NOT_OBSERVED', 'billing_reconciliation': 'UNVERIFIED',
        'cache_economics': 'UNVERIFIED', 'cache_control': 'UNIQUE_NONCE_EARLY_PREFIX_DIVERGENCE_MITIGATION_NOT_PROOF',
        'baseline_cached_input_tokens': baseline['cachedContentTokenCount'], 'optimized_cached_input_tokens': optimized['cachedContentTokenCount'],
        'baseline_output_tokens': baseline['candidatesTokenCount'], 'optimized_output_tokens': optimized['candidatesTokenCount'],
        'baseline_thoughts_tokens': baseline['thoughtsTokenCount'], 'optimized_thoughts_tokens': optimized['thoughtsTokenCount'],
        'baseline_total_tokens': baseline['totalTokenCount'], 'optimized_total_tokens': optimized['totalTokenCount'],
        'model_id': baseline['modelVersion'], 'baseline_ttft_ms': baseline['ttft_ms'], 'optimized_ttft_ms': optimized['ttft_ms'],
        'baseline_latency_ms': baseline['latency_ms'], 'optimized_latency_ms': optimized['latency_ms'],
        'total_latency_difference_including_pipeline_ms': str(delta),
        'ttft_difference_including_pipeline_ms': str(Decimal(str(optimized['ttft_ms'])) - Decimal(str(baseline['ttft_ms'])) + preparation),
        'pipeline_wall_ms': str(preparation), 'pipeline_cpu_ms': transformation['pipeline_cpu_ms'],
        'transform_wall_ms': transformation['transform_wall_ms'], 'transform_cpu_ms': transformation['transform_cpu_ms'],
        'gateway_preparation_ms': str(gateway), 'reference_billable_compute_seconds': str(charged_seconds),
        'break_even_execution_cost_usd_at_zero_latency_valuation': str(gross),
        'break_even_execution_seconds_at_zero_latency_valuation': str((gross - Decimal(cfg['reference_compute']['request_fee_usd'])) / compute_rate(cfg)),
        'break_even_latency_usd_per_added_second': str((gross - execution) / added) if added > 0 else None,
        'break_even_latency_status': 'FINITE_OBSERVED_PAIR' if added > 0 else 'NO_POSITIVE_ADDED_LATENCY_IN_THIS_PAIR',
        'latency_sensitivity': [{'usd_per_added_second': r, 'latency_penalty_usd': str(added * Decimal(r)),
            'modelled_net_saving_usd': str(gross - execution - added * Decimal(r)),
            'modelled_net_saving_percent': str((gross - execution - added * Decimal(r)) / before * 100)}
            for r in cfg['latency_sensitivity_usd_per_second']],
        'benchmark': bench, 'integrity_checks': {k: transformation[k] for k in (
            'numeric_integrity', 'negation_integrity', 'constraint_integrity', 'tool_chain_integrity',
            'structured_output_integrity', 'protected_fact_integrity', 'provenance_integrity', 'stable_prefix_integrity')}}
    return result


def services():
    calibration.runtime()  # Reverify frozen hashes; read no provider credentials.
    from siriusx_optimizer.contracts import ProviderCapabilities, ProviderPricing
    from siriusx_optimizer.provider_registry import ProviderRegistry
    registry = ProviderRegistry()
    pricing = ProviderPricing(provider='GEMINI', model=p.MODEL, input_cost_per_million=.25,
        cached_input_cost_per_million=.025, output_cost_per_million=1.50)
    registry.register(pricing,
        ProviderCapabilities(provider='GEMINI', model=p.MODEL, supports_prompt_cache=True, supports_native_compaction=False,
            supports_streaming=True, supports_tools=True, supports_vision=False, context_window=1048576,
            cache_minimum_tokens=1048576, cache_requires_exact_prefix=True))
    record = registry.get('GEMINI', p.MODEL)
    return pricing, record.capabilities


def prepare():
    cfg = config()
    ledger = Ledger(cfg)
    if (ROOT / 'run/state.json').exists():
        raise Stop('JOURNAL_NOT_REPLAYABLE')
    ledger.admit(18, 18)
    manifest = {'cases': list(f.CASES), 'nonces': {case: uuid4().hex for case in f.CASES}}
    calibration.atomic(ROOT / 'run/manifest.json', manifest)
    pricing, capabilities = services()
    benchmarks = {}
    for case in manifest['cases']:
        original, _ = f.fixture(case, manifest['nonces'][case])
        ctx = f.context(original, pricing, capabilities, compute_rate(cfg))
        optimized, _ = f.transform(original, ctx)
        if any(len(p.encode(f.native(f.render(r)))) > cfg['maximum_body_bytes'] for r in (original, optimized)):
            raise Stop('CAP_REACHED')
        benchmarks[case] = benchmark(original, ctx)
        print(json.dumps({'case': case, 'offline_integrity': 'PASS', 'samples': benchmarks[case]['samples']}), flush=True)
    calibration.atomic(ROOT / 'run/benchmarks.json', benchmarks)
    calibration.atomic(ROOT / 'run/state.json', {'status': 'PREPARED', 'stop_reason': 'NONE', 'records': [], 'results': []})
    ledger.save()
    print(json.dumps({'planned_http_calls': 36, 'new_live_calls': 0, 'maximum_new_reservation_usd': str(ledger.admit(18, 18))}))


async def collect(client, cfg, ledger, state, manifest, key):
    if state != {'status': 'PREPARED', 'stop_reason': 'NONE', 'records': [], 'results': []} or ledger.attempts:
        raise Stop('JOURNAL_NOT_REPLAYABLE')
    ledger.admit(18, 18)
    pricing, capabilities = services()
    benchmarks = load('run/benchmarks.json')
    for case in manifest['cases']:
        original, _ = f.fixture(case, manifest['nonces'][case])
        wall, cpu = perf_counter(), process_time()
        ctx = f.context(original, pricing, capabilities, compute_rate(cfg))
        optimized, transformation = f.transform(original, ctx)
        baseline_chat, optimized_chat = p.encode(f.render(original)), p.encode(f.render(optimized))
        transformation['pipeline_wall_ms'] = (perf_counter() - wall) * 1000
        transformation['pipeline_cpu_ms'] = (process_time() - cpu) * 1000
        pair = []
        for route, chat in (('DIRECT', baseline_chat), ('SIRIUSX', optimized_chat)):
            count = None
            for operation in ('COUNT', 'GENERATE'):
                await asyncio.sleep(cfg['minimum_interval_seconds'])
                state['status'] = 'IN_FLIGHT'
                calibration.atomic(ROOT / 'run/state.json', state)
                record = await asyncio.wait_for(observe(client, cfg, ledger, manifest, key, case=case, route=route,
                    operation=operation, chat=chat, order=len(state['records']) + 1, count=count), cfg['timeout_seconds'])
                state['records'].append(record)
                calibration.atomic(ROOT / 'run/state.json', state)
                print(json.dumps({k: record[k] for k in ('case', 'route', 'operation', 'http_status', 'error', 'order')}), flush=True)
                if record['error'] != 'NONE':
                    raise Stop(record['error'])
                count = record['countTokens']
                if operation == 'GENERATE':
                    pair.append(record)
        state['results'].append(summarize(*pair, transformation, benchmarks[case], cfg))
        calibration.atomic(ROOT / 'run/state.json', state)
        original, optimized, baseline_chat, optimized_chat = (None,) * 4
    state['status'] = 'COMPLETE'


def report(state, ledger):
    result = {'status': state['status'], 'stop_reason': state['stop_reason'], 'passing_pairs': len(state['results']),
        'planned_pairs': 9, 'new_attempts': ledger.attempts, 'cumulative_attempts': ledger.base['attempts'] + ledger.attempts,
        'cumulative_charged_or_reserved_usd': str(Decimal(ledger.base['charged_or_reserved_usd']) + ledger.charged),
        'spend_cap_usd': '1.00', 'attempt_limit': ledger.cfg['maximum_total_attempts'],
        'cache_economics': 'UNVERIFIED', 'production_optimization_enabled': False,
        'semantic_compression_enabled': False, 'model_routing_enabled': False, 'automatic_retries': 0}
    calibration.atomic(ROOT / 'run/result.json', result)
    lines = ['# SiriusX Prism — Gemini deterministic deduplication study', '',
        'Only the external synthetic adapter uses DEDUPLICATE. Frozen RC1 and its normal gateway remain unchanged.', '',
        ('Provider gross savings are verified arithmetic from native usage at configured **uncached** prices. '
        'They are not invoice savings or proof of cache misses. Missing cached usage remains null. '
        'Infrastructure and net savings are MODELLED, not observed dollars. No marketing or production claim.'), '',
        '| Run metadata | Value |', '|---|---|']
    lines.extend(f'| {k} | {v} |' for k, v in result.items())
    lines += ['', '## All passing pairs', '', '| Case | Input before | Input after | Removed % | Provider before USD | Provider after USD | Gross USD | Gross % | Execution USD (modelled) | Net USD at $0/s (modelled) | Quality |',
        '|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|']
    for r in state['results']:
        fields = ('case', 'original_input_tokens', 'forwarded_input_tokens', 'token_reduction_percent',
            'baseline_provider_cost_usd', 'optimized_provider_cost_usd', 'provider_gross_saving_usd',
            'provider_gross_saving_percent', 'execution_cost_usd')
        lines.append('| ' + ' | '.join(str(r[k]) for k in fields) + ' | ' + r['latency_sensitivity'][0]['modelled_net_saving_usd'] + ' | PASS |')
    if state['results']:
        best = max(state['results'], key=lambda r: Decimal(r['provider_gross_saving_usd']))
        lines += ['', '## Best measured representative', '', '| Metric | Value |', '|---|---|']
        lines.extend(f'| {k} | {v} |' for k, v in best.items() if k not in {'benchmark', 'integrity_checks', 'latency_sensitivity'})
        lines += ['', '### Latency valuation sensitivity', '', '| USD per added second | Penalty USD | Modelled net USD | Modelled net % |', '|---|---:|---:|---:|']
        lines.extend('| ' + ' | '.join(row.values()) + ' |' for row in best['latency_sensitivity'])
        lines += ['', '### Optimizer benchmark, provider generation excluded', '', '| Metric | Value |', '|---|---|']
        lines.extend(f'| {k} | {v} |' for k, v in best['benchmark'].items())
        lines += ['', '### Integrity checks', '', '| Check | Status |', '|---|---|']
        lines.extend(f'| {k} | {v} |' for k, v in best['integrity_checks'].items())
    lines += ['', '## Method and limits', '',
        ('Each case has a fresh 128-bit diagnostic nonce at the start of its system prefix and inside its synthetic units. '
        'Both members of a pair retain the same nonce and protected system/tools/history. The first duplicate follows the first evidence unit, '
        'so removal causes early prefix divergence. No explicit cache object is created. This mitigates reuse; without native cache metadata it does '
        'not prove that every implicit hit was prevented. A positive returned cached-token count stops the study rather than being silently ignored. '
        'CACHE ECONOMICS: UNVERIFIED FOR GEMINI IN CURRENT TEST CONFIGURATION. '
        '[Google caching documentation](https://ai.google.dev/gemini-api/docs/generate-content/caching).'), '',
        ('Reference infrastructure is warm marginal Cloud Run request-based active pricing in us-central1, checked 2026-09-27: '
        '1 vCPU × $0.000024/s plus 2 GiB × $0.0000025/s = $0.000029/s ($0.1044/hour). '
        'Modelled execution cost = ceil((local preparation + gateway preparation) / 100 ms) × 100 ms × $0.000029/s + $0.0000004 request fee. '
        'Minimum charged interval is 100 ms. The full reference allocation is charged, not just sampled CPU. '
        'It excludes provider waiting/generation, cold starts, idle standing capacity, network and account-specific tax/discounts. '
        'It is not this local machine\'s invoice or a complete hosted gateway TCO. '
        '[Official Cloud Run pricing](https://cloud.google.com/run/pricing).'), '',
        ('Gross = native baseline usage × configured prices − native optimized usage × configured prices. '
        'Net(sensitivity) = gross − modelled execution cost − max(0, measured pair latency difference including preparation) × valuation. '
        'The $0, $0.001, $0.01 and $0.10 per added second values are policy sensitivity scenarios, not measured human valuations. '
        'Sequential pair latency contains provider variance; break-even valuation is conditional on that observation. '
        'Provider rates are $0.25 input and $1.50 output including thoughts per million, independently of this key\'s unknown billing tier. '
        '[Official Gemini pricing](https://ai.google.dev/gemini-api/docs/pricing).'), '',
        ('Quality requires exact preservation of the distinct full evidence units, source attribution, system instructions, tool definitions, '
        'valid tool history, numbers, negations, constraints and schema. The frozen evaluator checks canonical idempotent sets, '
        'and live structured output must exactly match all expected fields. This is a narrow synthetic proof, not a general equivalence guarantee. '
        'All nine cases are locally benchmarked with 31 repeats and a separate tracemalloc run. Memory is incremental Python allocations, not RSS. '
        'Approximate corpus sizes are estimated before dispatch; actual Gemini counts are reported without normalization.'), '',
        ('Staging planner policy: $0.000001 minimum saving, 0% minimum percentage and 1,000 ms transform ceiling. '
        'These explicitly separate experiment settings permit small measurements; frozen production defaults are not altered. '
        'Only DEDUPLICATE is a candidate. Modelled negative latency scenarios are reported, not selected for production.'), '',
        ('Existing calibration and failed reservations remain retained. Count preflights each retain $0.001 pending billing evidence. '
        'Completed/stopped journals are not replayable. No raw prompt, response, API key or header is persisted.')]
    (ROOT / 'ECONOMIC_PROOF_REPORT.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--prepare', action='store_true')
    args = parser.parse_args()
    logging.disable(logging.CRITICAL)
    locks, key, state, ledger = [], None, None, None
    try:
        if args.prepare:
            prepare()
            return 0
        cfg, manifest, state = config(), load('run/manifest.json'), load('run/state.json')
        ledger = Ledger(cfg)
        if state['status'] != 'PREPARED' or ledger.attempts:
            raise Stop('JOURNAL_NOT_REPLAYABLE')
        ledger.admit(18, 18)
        if not os.isatty(0):
            raise Stop('INTERACTIVE_INPUT_REQUIRED')
        calibration.acquire_locks(locks)
        lock = ROOT / 'run.lock'
        fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        os.close(fd)
        locks.append(lock)
        print('READY FOR HIDDEN KEY INPUT. No new live calls yet. 36 calls maximum; no retries; $1 cap.', flush=True)
        key = getpass.getpass('Gemini deduplication key (hidden): ')
        if not key or not key.isascii() or len(key) > 512 or any(c.isspace() for c in key):
            raise Stop('HARNESS_FAILED')
        async def execute():
            async with httpx.AsyncClient(timeout=cfg['timeout_seconds'], trust_env=False, follow_redirects=False) as client:
                await collect(client, cfg, ledger, state, manifest, key)
        asyncio.run(execute())
        calibration.atomic(ROOT / 'run/state.json', state)
        print(json.dumps(report(state, ledger)))
        return 0
    except (Exception, KeyboardInterrupt) as exc:
        reason = str(exc) if type(exc) in (Stop, p.Stop) else 'TIMEOUT' if isinstance(exc, asyncio.TimeoutError) else 'HARNESS_FAILED'
        if ledger is not None and locks and ledger.attempts:
            state['status'], state['stop_reason'] = 'STOPPED', reason
            calibration.atomic(ROOT / 'run/state.json', state)
            report(state, ledger)
        print('GEMINI_DEDUP_STOPPED: ' + reason)
        return 2
    finally:
        key = None
        for lock in locks:
            lock.unlink(missing_ok=True)


if __name__ == '__main__':
    raise SystemExit(main())
