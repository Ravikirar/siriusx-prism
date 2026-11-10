"""Manual synthetic DEDUPLICATE continuation after native NO_OP calibration."""
# ruff: noqa: BLE001 -- Never include payload-bearing exceptions in errors.
import argparse
import asyncio
import getpass
import json
import logging
import os
from decimal import Decimal

import gemini_calibration as c
import gemini_protocol as p
import httpx
from dedup_adapter import prepare

LABELS = {'strategy': 'DEDUPLICATE', 'quality': 'PASS', 'production_optimization_enabled': False,
    'billing_basis': 'OBSERVED_NATIVE_USAGE_CONFIGURED_PAID_RATES_NOT_ACCOUNT_BILL',
    'generalization': 'ONE_SYNTHETIC_IDEMPOTENT_EVIDENCE_PAIR_ONLY'}
NUMBERS = {'original_input_tokens', 'forwarded_input_tokens', 'baseline_cached_input_tokens',
    'optimized_cached_input_tokens', 'baseline_output_tokens', 'optimized_output_tokens',
    'baseline_thinking_tokens', 'optimized_thinking_tokens', 'baseline_provider_cost_estimate_usd',
    'optimized_provider_cost_estimate_usd', 'optimization_overhead_usd', 'latency_penalty_usd',
    'net_saving_usd', 'net_saving_percent', 'ttft_difference_ms', 'total_latency_difference_ms',
    'local_preparation_latency_ms', 'gateway_preparation_latency_ms', 'compressor_cost_usd'}


def checked_proof(value):
    try:
        assert type(value) is dict and set(value) == set(LABELS) | NUMBERS
        assert all(value[k] == v for k, v in LABELS.items())
        for name in NUMBERS:
            v = value[name]
            assert type(v) in (int, float, str) and Decimal(str(v)).is_finite()
        assert Decimal(str(value['net_saving_usd'])) > 0
        assert value['forwarded_input_tokens'] < value['original_input_tokens']
        return value
    except Exception:
        raise p.Stop('HARNESS_FAILED') from None


def summarize(baseline, optimized, metadata, cfg):
    if any(r['error'] != 'NONE' or r['quality'] != 'PASS' for r in (baseline, optimized)):
        raise p.Stop('QUALITY_FAIL')
    if any(r['cachedContentTokenCount'] is None or r['provider_cost_estimate_usd'] is None for r in (baseline, optimized)):
        raise p.Stop('CACHE_USAGE_UNREPORTED')
    if optimized['promptTokenCount'] >= baseline['promptTokenCount']:
        raise p.Stop('ACCOUNTING_INCONSISTENT')
    if any(cfg[k] is None for k in ('optimization_infrastructure_usd_per_second', 'latency_penalty_usd_per_ms')):
        raise p.Stop('OVERHEAD_UNPRICED')
    local = Decimal(str(metadata['preparation_latency_ms']))
    gateway = Decimal(str(optimized['adapter_prepare_latency_ms']))
    overhead = (local + gateway) / 1000 * Decimal(cfg['optimization_infrastructure_usd_per_second'])
    delta = Decimal(str(optimized['latency_ms'])) - Decimal(str(baseline['latency_ms'])) + local
    penalty = max(delta, Decimal(0)) * Decimal(cfg['latency_penalty_usd_per_ms'])
    before, after = Decimal(baseline['provider_cost_estimate_usd']), Decimal(optimized['provider_cost_estimate_usd'])
    net, percent = before - after - overhead - penalty, (before - after - overhead - penalty) / before * 100
    from siriusx_optimizer.config import default_policy
    policy = default_policy()
    if net <= 0 or net < Decimal(str(policy.minimum_net_saving_usd)) or percent < Decimal(str(policy.minimum_net_saving_percent)):
        raise p.Stop('NET_VALUE_BELOW_MARGIN')
    if delta > Decimal(str(policy.max_added_latency_ms)):
        raise p.Stop('LATENCY_BUDGET_EXCEEDED')
    if baseline['ttft_ms'] is None or optimized['ttft_ms'] is None:
        raise p.Stop('STREAM_INVALID')
    return checked_proof(LABELS | {
        'original_input_tokens': baseline['promptTokenCount'], 'forwarded_input_tokens': optimized['promptTokenCount'],
        'baseline_cached_input_tokens': baseline['cachedContentTokenCount'], 'optimized_cached_input_tokens': optimized['cachedContentTokenCount'],
        'baseline_output_tokens': baseline['candidatesTokenCount'], 'optimized_output_tokens': optimized['candidatesTokenCount'],
        'baseline_thinking_tokens': baseline['thoughtsTokenCount'] or 0, 'optimized_thinking_tokens': optimized['thoughtsTokenCount'] or 0,
        'baseline_provider_cost_estimate_usd': str(before), 'optimized_provider_cost_estimate_usd': str(after),
        'optimization_overhead_usd': str(overhead), 'latency_penalty_usd': str(penalty),
        'net_saving_usd': str(net), 'net_saving_percent': str(percent),
        'ttft_difference_ms': optimized['ttft_ms'] - baseline['ttft_ms'] + float(local),
        'total_latency_difference_ms': str(delta), 'local_preparation_latency_ms': str(local),
        'gateway_preparation_latency_ms': str(gateway), 'compressor_cost_usd': '0'})


async def collect(client, cfg, ledger, state, key, providers):
    c.validate_state(state)
    if state['status'] != 'ACCOUNTING_COMPLETE' or ledger.attempts != 22 or len(state['records']) != 22:
        raise p.Stop('CALIBRATION_NOT_PASSED')
    if any(cfg[k] is None for k in ('optimization_infrastructure_usd_per_second', 'latency_penalty_usd_per_ms')):
        raise p.Stop('OVERHEAD_UNPRICED')
    if any(r['cachedContentTokenCount'] is None for r in state['records'][1:22:2]):
        raise p.Stop('CACHE_USAGE_UNREPORTED')
    ledger.admit(2, 2)
    route = providers.original_route(p.MODEL)
    transformed = prepare(providers.pricing(route), providers.capabilities(route),
        infrastructure_usd_per_second=cfg['optimization_infrastructure_usd_per_second'],
        latency_usd_per_ms=cfg['latency_penalty_usd_per_ms'])
    # This explicitly invokes only the real DEDUPLICATE core in the external
    # synthetic adapter. The frozen gateway continues to plan NO_OP.
    for route, body in (('DIRECT', transformed.original_wire), ('SIRIUSX', transformed.optimized_wire)):
        await c.pair(client, cfg, ledger, state, key, route=route, stream=True, chat=p.encode(body), proof=True)
    state['proof'] = summarize(state['records'][23], state['records'][25], transformed.metadata, cfg)
    state['status'] = 'PROOF_COMPLETE'
    c.validate_state(state)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--prepare', action='store_true')
    args = parser.parse_args()
    logging.disable(logging.CRITICAL)
    locks, key, state, ledger = [], None, None, None
    try:
        providers, _, _, _ = c.runtime()
        cfg = c.config()
        state = c.validate_state(json.loads((c.ROOT / 'run/state.json').read_text()))
        ledger = c.Ledger(cfg, c.ROOT / 'run')
        if state['status'] != 'ACCOUNTING_COMPLETE' or ledger.attempts != 22:
            raise p.Stop('CALIBRATION_NOT_PASSED')
        if any(cfg[k] is None for k in ('optimization_infrastructure_usd_per_second', 'latency_penalty_usd_per_ms')):
            raise p.Stop('OVERHEAD_UNPRICED')
        if any(r['cachedContentTokenCount'] is None for r in state['records'][1:22:2]):
            raise p.Stop('CACHE_USAGE_UNREPORTED')
        ledger.admit(2, 2)
        if args.prepare:
            print(json.dumps({'prepared_provider_http_calls': 4, 'real_requests': 0}))
            return 0
        if not os.isatty(0):
            raise p.Stop('INTERACTIVE_INPUT_REQUIRED')
        c.acquire_locks(locks)
        key = getpass.getpass('Gemini synthetic DEDUPLICATE key (hidden): ')
        if not key or not key.isascii() or len(key) > 512 or any(ch.isspace() for ch in key):
            raise p.Stop('HARNESS_FAILED')
        async def execute():
            async with httpx.AsyncClient(timeout=cfg['timeout_seconds'], trust_env=False, follow_redirects=False) as client:
                await collect(client, cfg, ledger, state, key, providers)
        asyncio.run(execute())
        c.atomic(c.ROOT / 'run/state.json', state)
        print(json.dumps(c.report(state, ledger)))
        return 0
    except (Exception, KeyboardInterrupt) as exc:
        reason = str(exc) if type(exc) is p.Stop else 'TIMEOUT' if isinstance(exc, asyncio.TimeoutError) else 'HARNESS_FAILED'
        if locks and ledger is not None and ledger.attempts > 22:
            state['status'], state['stop_reason'] = 'STOPPED', reason
            c.atomic(c.ROOT / 'run/state.json', state)
            c.report(state, ledger)
        print('GEMINI_DEDUPLICATE_GATED: ' + reason)
        return 2
    finally:
        key = None
        for lock in locks:
            lock.unlink(missing_ok=True)


if __name__ == '__main__':
    raise SystemExit(main())
