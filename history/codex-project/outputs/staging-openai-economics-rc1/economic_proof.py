"""Two-call synthetic deduplication proof, gated by complete accounting and prices."""
# ruff: noqa: BLE001 -- Only fixed failure labels escape credential-bearing operations.
from decimal import Decimal

import calibration as c
from deterministic_adapter import prepare


def summarize(baseline, optimized, metadata, infrastructure_rate, latency_rate):
    if any(r['error'] != 'NONE' or r['quality'] != 'PASS' for r in (baseline, optimized)):
        raise c.Stop('QUALITY_FAIL')
    if optimized['prompt_tokens'] >= baseline['prompt_tokens']:
        raise c.Stop('ACCOUNTING_INCONSISTENT')
    # Actual cached/uncached distribution is included in both prices already.
    before = Decimal(baseline['usage_priced_cost_usd'])
    after = Decimal(optimized['usage_priced_cost_usd'])
    overhead = Decimal(metadata['local_infrastructure_estimate_usd']) + (
        Decimal(str(metadata['gateway_prepare_latency_ms'])) / 1000 * Decimal(str(infrastructure_rate)))
    latency_delta = Decimal(str(optimized['latency_ms'])) - Decimal(str(baseline['latency_ms'])) + Decimal(str(metadata['preparation_latency_ms']))
    penalty = max(Decimal(0), latency_delta) * Decimal(str(latency_rate))
    net = before - after - overhead - penalty
    percent = net / before * 100 if before else Decimal(0)
    from siriusx_optimizer.config import default_policy
    policy = default_policy()
    if net <= 0 or net < Decimal(str(policy.minimum_net_saving_usd)) or percent < Decimal(str(policy.minimum_net_saving_percent)):
        raise c.Stop('NET_VALUE_BELOW_MARGIN')
    if latency_delta > Decimal(str(policy.max_added_latency_ms)):
        raise c.Stop('LATENCY_BUDGET_EXCEEDED')
    return {'strategy': 'DEDUPLICATE', 'integration': metadata['integration'],
        'baseline_tokens': baseline['prompt_tokens'], 'optimized_tokens': optimized['prompt_tokens'],
        'token_reduction': baseline['prompt_tokens'] - optimized['prompt_tokens'],
        'baseline_usage_priced_cost_usd': str(before), 'optimized_usage_priced_cost_usd': str(after),
        'measured_preparation_latency_ms': metadata['preparation_latency_ms'], 'infrastructure_estimate_usd': str(overhead),
        'latency_penalty_estimate_usd': str(penalty), 'compressor_cost_usd': '0',
        'net_saving_at_configured_rates_usd': str(net), 'net_saving_percent': str(percent),
        'baseline_ttft_ms': baseline['ttft_ms'], 'optimized_ttft_ms': optimized['ttft_ms'],
        'total_latency_delta_ms': str(latency_delta), 'quality': 'PASS',
        'billing_basis': 'OBSERVED_USAGE_CONFIGURED_RATES_NOT_INVOICE', 'billing_reconciliation': 'UNVERIFIED',
        'generalization': 'ONE_SYNTHETIC_IDEMPOTENT_EVIDENCE_PAIR_NOT_A_GENERAL_QUALITY_GUARANTEE'}


async def collect(client, config, ledger, state, key):
    if state['status'] != 'ACCOUNTING_COMPLETE' or len(state['records']) != 11 or state['repeatability'] is None:
        raise c.Stop('CALIBRATION_NOT_PASSED')
    if config['optimization_infrastructure_usd_per_second'] is None or config['latency_penalty_usd_per_ms'] is None:
        raise c.Stop('OVERHEAD_UNPRICED')
    from siriusx_optimizer.runtime_config import RuntimeConfig
    providers, _, _, _ = RuntimeConfig.from_env().services()
    route = providers.original_route(c.MODEL)
    transform = prepare(providers.pricing(route), providers.capabilities(route),
        infrastructure_usd_per_second=config['optimization_infrastructure_usd_per_second'],
        latency_usd_per_ms=config['latency_penalty_usd_per_ms'])
    import asyncio
    for order, route, payload in [(12, 'DIRECT', transform.original_wire), (13, 'SIRIUSX', transform.optimized_wire)]:
        await asyncio.sleep(config['minimum_interval_seconds'])
        state['status'] = 'IN_FLIGHT_PROOF'
        c.atomic(c.ROOT / 'run/state.json', state)
        record = await asyncio.wait_for(c.observe(client, config, ledger, route, True, key, order,
            request_payload=payload, expected_text='50'), config['timeout_seconds'])
        state['records'].append(record)
        c.atomic(c.ROOT / 'run/state.json', state)
        if record['error'] != 'NONE':
            raise c.Stop(record['error'])
    probe = (await client.get('http://127.0.0.1:8185/__economic_probe')).json()
    prepare_latency = probe['gateway_prepare_latency_ms']
    if type(prepare_latency) not in (float, int) or not 0 <= prepare_latency <= 1000:
        raise c.Stop('HARNESS_FAILED')
    metadata = transform.metadata | {'gateway_prepare_latency_ms': prepare_latency}
    state['economic_proof'] = summarize(state['records'][-2], state['records'][-1], metadata,
        config['optimization_infrastructure_usd_per_second'], config['latency_penalty_usd_per_ms'])
    state['status'] = 'PROOF_COMPLETE'


def main():
    """Resume only the unsent economic pair; never replay calibration or failures."""
    import argparse
    import asyncio
    import getpass
    import json
    import logging
    import os
    import sys

    import httpx

    parser = argparse.ArgumentParser()
    parser.add_argument('--prepare', action='store_true')
    args = parser.parse_args()
    logging.disable(logging.CRITICAL)
    sys.path.insert(0, str(c.ROOT.parent / 'staging-inception-rc1'))
    import staging
    staging.verify_release()
    from siriusx_optimizer.runtime_config import RuntimeConfig
    os.environ['SIRIUSX_REGISTRY_PATH'] = str(c.ROOT / 'registry.json')
    os.environ['SIRIUSX_ALLOWED_ROUTES'] = json.dumps([['OPENAI', c.MODEL]])
    os.environ['SIRIUSX_PRIVACY_STATUS'] = 'ALLOWED'
    RuntimeConfig.from_env().services()
    locks, key, state, ledger = [], None, None, None
    try:
        config = c.config()
        state = c.validate_state(json.loads((c.ROOT / 'run/state.json').read_text()))
        ledger = c.Ledger(config, c.ROOT / 'run')
        if state['status'] != 'ACCOUNTING_COMPLETE' or ledger.attempts != 11:
            raise c.Stop('CALIBRATION_NOT_PASSED')
        if any(config[field] is None for field in ('optimization_infrastructure_usd_per_second', 'latency_penalty_usd_per_ms')):
            raise c.Stop('OVERHEAD_UNPRICED')
        ledger.admit(2)
        if args.prepare:
            print(json.dumps({'prepared_calls': 2, 'real_requests': 0}))
            return 0
        if not os.isatty(0):
            raise c.Stop('HARNESS_FAILED')
        for profile in (c.ROOT, c.ROOT.parent / 'staging-inception-rc1', c.ROOT.parent / 'staging-rc1'):
            lock = profile / 'run.lock'
            fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.close(fd)
            locks.append(lock)
        key = getpass.getpass('OpenAI economic-proof key (hidden): ')
        if not key or not key.startswith('sk-') or not key.isascii() or any(ch.isspace() for ch in key):
            raise c.Stop('HARNESS_FAILED')
        async def execute():
            async with httpx.AsyncClient(timeout=30, trust_env=False, follow_redirects=False) as client:
                await collect(client, config, ledger, state, key)
        asyncio.run(execute())
        c.atomic(c.ROOT / 'run/state.json', state)
        print(json.dumps(c.report(state, ledger)))
        return 0
    except (Exception, KeyboardInterrupt) as exc:
        reason = str(exc) if type(exc) is c.Stop else 'HARNESS_FAILED'
        if locks and ledger is not None and ledger.attempts > 11:
            state['status'], state['stop_reason'] = 'STOPPED', reason
            c.atomic(c.ROOT / 'run/state.json', state)
            c.report(state, ledger)
        print('ECONOMIC_PROOF_GATED: ' + reason)
        return 2
    finally:
        key = None
        for lock in locks:
            lock.unlink(missing_ok=True)


if __name__ == '__main__':
    raise SystemExit(main())
