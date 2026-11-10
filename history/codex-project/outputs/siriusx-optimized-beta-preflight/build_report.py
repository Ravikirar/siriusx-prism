"""Offline report builder. Reads pinned evidence; makes no provider requests."""

from collections import Counter
import json
from pathlib import Path
import runpy
import sys
import xml.etree.ElementTree as ET

HERE = Path(__file__).resolve().parent
OUT = HERE.parent
for folder in ('siriusx-beta2-final-preflight', 'siriusx-beta2-gemini38-profile',
               'siriusx-beta2-gemini38-economics-correction',
               'siriusx-optimized-mini-tranche', 'siriusx-beta2', 'siriusx'):
    sys.path.insert(0, str(OUT / folder))

import beta_tranche as beta
import high_duplicate_cohort as cohort
import native_protocol as protocol


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def make():
    checks = runpy.run_path(str(OUT/'siriusx-beta2-final-preflight/build_report.py'),
                            run_name='preservation_only')['preservation']()
    assert len(checks) == 260 and all(checks.values())
    suite = ET.parse(HERE/'targeted-tests.xml').getroot()
    cases = list(suite.iter('testcase'))
    failed = sum(any(case.find(tag) is not None for tag in ('failure', 'error')) for case in cases)
    skipped = sum(case.find('skipped') is not None for case in cases)
    assert len(cases) >= 84 and failed == skipped == 0
    checkpoint = OUT/'siriusx-optimized-mini-tranche-resume'
    state = read(checkpoint/'run/state.json')
    summary = read(checkpoint/'summary.json')
    verified = read(checkpoint/'POST_RUN_VERIFICATION.json')
    ops = read(checkpoint/'run/operations.json')
    original_ops = read(OUT/'siriusx-optimized-mini-tranche/run/operations.json')
    assert verified['result'] == 'PASS' and summary['completed_pairs'] == 2
    assert state['stop_reason'] == 'PROVIDER_TRANSIENT_503'
    assert len(state['pairs']) == 2 and all(row['completed'] for row in state['pairs'])
    assert all(row['direct']['streaming'] == row['optimized']['streaming'] == 'PASS'
               for row in state['pairs'])
    assert state['privacy_incidents'] == state['secret_incidents'] == state['tool_integrity_incidents'] == 0
    assert ops[-1]['pair'] == 'C' and ops[-1]['route'] == 'DIRECT' and ops[-1]['http_status'] == 503
    assert not any(op['route'] == 'SIRIUSX' and op['pair'] == 'C' for op in ops)
    generation_ops = [op for op in original_ops + ops if op['route'] != 'COUNT' and op.get('attempted')]
    assert len(generation_ops) == 6
    provider_failures = sum(beta.provider_unavailable(op.get('http_status')) for op in generation_ops)
    assert provider_failures == 2
    metrics = beta.aggregate(state['pairs'], provider_attempts=6,
                             provider_failures=provider_failures,
                             quality_evaluations=2, quality_failures=0)
    assert metrics['provider_input_gross_saving_usd'] == summary['gross_saving_usd']
    assert metrics['modelled_net_saving_usd'] == summary['modelled_net_saving_usd']
    candidates = [beta.offline_candidate(i, cohort, protocol) for i in range(1, 26)]
    assert len({candidate['original_body_sha256'] for candidate in candidates}) == 25
    assert all(candidate['offline_integrity'] == 'PASS' for candidate in candidates)
    # Fresh bodies lack exact provider count receipts: fail closed. Historical
    # A/B receipts cannot be borrowed to qualify these distinct payloads.
    assert not any(candidate['live_eligible'] for candidate in candidates)
    status = {
        'live_optimization_proof': 'PASSED',
        'original_three_pair_campaign': 'STOPPED_PROVIDER_TRANSIENT_503',
        'preflight': 'BLOCKED',
        'blocker': 'EXACT_NATIVE_COUNT_RECEIPTS_MISSING_FOR_NEW_BODIES',
        'new_candidates_prepared': len(candidates), 'new_workloads_qualified': 0,
        'historical_distinct_qualified_bodies': 2,
        'model': 'gemini-3.8-flash', 'cache_economics': 'UNVERIFIED',
        'max_matched_workloads': beta.MAX_PAIRS, 'max_generation_attempts': beta.MAX_GENERATIONS,
        'tranche_subcap_usd': str(beta.TRANCHE_SUBCAP_USD),
        'per_generation_reservation_usd': str(beta.PER_GENERATION_RESERVATION_USD),
        'current_lifetime_reserved_usd': verified['budget']['lifetime_reserved_usd'],
        'global_cap_usd': verified['budget']['cap_usd'],
        'provider_failure_policy': '3 consecutive 429/5xx OR >=4 of last 10 provider operations; opened breaker remains open',
        'no_automatic_retries': True, 'no_live_calls_this_task': True,
        'global_optimization_enabled': False, 'rc1_changed': False,
        'targeted_tests_passed': len(cases), 'targeted_tests_failed': failed,
        'preservation_checks_passed': len(checks),
        'metrics_completed_pairs_only': metrics,
        'candidate_mix': dict(Counter(candidate['style'] for candidate in candidates)),
        'duplicate_unit_counts': dict(Counter(str(candidate['exact_duplicate_units']) for candidate in candidates)),
    }
    HERE.mkdir(parents=True, exist_ok=True)
    (HERE/'candidate_manifest.json').write_text(json.dumps(candidates, indent=2, ensure_ascii=False)+'\n', encoding='utf-8')
    (HERE/'status.json').write_text(json.dumps(status, indent=2, ensure_ascii=False)+'\n', encoding='utf-8')
    rows = ['# Optimized private beta — offline pre-flight', '',
        'LIVE OPTIMIZATION PROOF: PASSED', '',
        'The two independent, completed A/B DIRECT–SiriusX pairs passed exact native input accounting, '
        'request-body/model binding, streaming, output quality, integrity, privacy and tool checks. '
        'Each removed >2,000 provider input tokens, retained CACHE_INELIGIBLE, had positive gross and modeled '
        'net value, and spent <500 ms in local optimization. This is a proof of those two workloads only.', '',
        'The original three-pair mini-tranche remains **stopped**, because Pair C DIRECT returned HTTP 503 '
        '(PROVIDER_TRANSIENT_503). C optimized was never sent. Its evidence and dollar hold remain in the '
        'unchanged run journal. The first DIRECT 503 is also preserved. Neither failed attempt enters '
        'matched-pair savings. No provider call or retry occurred in this pre-flight.', '',
        '| Completed pair | Direct → optimized input | Removed | Direct provider cost | Optimized provider cost | Input gross saving | SiriusX execution | Modeled net | Optimization ms | Request TTFT Δ ms | Total latency Δ ms | Quality/integrity |',
        '|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|']
    for pair in metrics['completed_pair_metrics']:
        rows.append('| {pair} | {direct_input_tokens} → {optimized_input_tokens} | {removed_tokens} ({reduction_percent}%) | ${direct_provider_cost_usd} | ${optimized_provider_cost_usd} | ${provider_input_gross_saving_usd} | ${siriusx_execution_cost_usd} | ${modelled_net_saving_usd} | {optimization_latency_ms:.2f} | {ttft_delta_ms:.2f} | {total_latency_delta_ms:.2f} | {quality}/{integrity} |'.format(**pair))
    rows += ['',
        f'Across **2 completed pairs**: verified provider **input** saving ${metrics["provider_input_gross_saving_usd"]} '
        f'({metrics["aggregate_gross_saving_percent"]}% of baseline input cost); modeled net '
        f'${metrics["modelled_net_saving_usd"]} ({metrics["aggregate_modelled_net_percent"]}% of the '
        'unchanged policy baseline with equal output allowance). The direct/optimized provider-cost cells include '
        'observed output cost. The unchanged modeled net retains execution cost and latency penalty. '
        'These are configured-rate estimates, not invoice reconciliation or a general average.', '',
        f'Median native token reduction: {metrics["median_tokens_removed"]} tokens '
        f'({metrics["median_reduction_percent"]:.2f}%). Median/P95 local optimization latency: '
        f'{metrics["median_optimization_latency_ms"]:.2f}/{metrics["p95_optimization_latency_ms"]:.2f} ms '
        '(descriptive only, n=2). Quality failure rate: 0/2 evaluated optimized pairs. '
        'Provider failure rate: 2/6 generation attempts (both DIRECT HTTP 503, including original attempt). '
        'No inference about future provider availability follows from six attempts.', '',
        'CACHE ECONOMICS: UNVERIFIED. No cache saving is included or claimed.', '',
        '## Proposed tranche controls', '',
        'This is **pre-flight only**. Twenty-five distinct public synthetic payloads were generated and '
        'passed offline deterministic transformation/integrity checks. They cover actual exact-duplicate '
        'unit densities 18/28 (~64.29%), 20/28 (~71.43%), and 21/28 (75%), plus plain text, Hindi/Unicode, '
        'numbers, negation, structured JSON output and retained tool protocol. The prior nominal 65% '
        'qualified fixture actually used a 75% construction; this new true ~65% group has no provider '
        'proof of >=2,000 removable tokens. No native token count, cache state or positive economics is '
        'inferred for any changed body.', '',
        'Every new candidate requires countTokens receipts for the exact original and transformed native '
        'body/model and a fresh count before optimized dispatch. The unchanged gate must establish original '
        '<=3,300 and <4,096, no explicit cache reference, CACHE_INELIGIBLE, >=2,000 removable provider '
        'tokens, privacy/route PASS, integrity/quality PASS, READY worker, positive gross and net value, '
        'and full pre-provider optimization <=500 ms. A candidate failing any gate is excluded/NO_OP; '
        'UNKNOWN cache stays NO_OP. Offline integrity does not qualify a live request.', '',
        'For this proposed beta, an independent DIRECT 429/5xx marks that pair PROVIDER_UNAVAILABLE, '
        'retains its evidence and full conservative reservation, and forbids its optimized counterpart. '
        'The next independent pair may proceed only while the provider circuit breaker remains closed. '
        'The breaker opens for **3 consecutive 429/5xx** or **at least 4 failures in the last 10 provider '
        'operations** (native counts and generations); it remains open for the tranche. Other HTTP failures '
        'and hard safety/economic gates stop the tranche. No automatic retries. Incomplete or unavailable '
        'pairs are excluded from savings; prior completed pairs remain counted.', '',
        'Proposed maximum: **25 independent matched workloads**, **50 generation attempts** and, if '
        'all complete, up to 100 exact count operations. New tranche sub-cap **$0.22**: 50 worst-case '
        '$0.004395 generation reservations = $0.21975. This is below the unchanged $0.25 daily '
        'ceiling and leaves $0.00025 sub-cap margin. The unchanged $0.10 hourly, $0.02 per-request, '
        '$1 lifetime, rate/admission and privacy controls also remain authoritative. Reserve before '
        'every dispatch in the retained shared ledger; zero-dollar count operations still consume admissions. '
        'The dry-run control module cannot reserve or dispatch. Current conservative lifetime hold is '
        f'${verified["budget"]["lifetime_reserved_usd"]}/$1, including both failed 503 holds. No new '
        'spend was reserved here.', '',
        'New exact Gemini receipts and a separately approved, operator-started runner are still needed '
        'before this varied cohort can be called READY. The existing two unique historical bodies are '
        'not substituted for 25 independent workloads. No live optimized request is approved by this report.', '',
        'Optimized beta pre-flight: BLOCKED',
        'Qualified workloads: 0/25 new; 2 historical distinct bodies (A/B) already used for live proof',
        'Provider-failure policy: no retries; 3 consecutive 429/5xx or >=4/10 provider operations opens breaker',
        'Tranche request cap: 25 matched workloads; 50 generation attempts; up to 100 count operations',
        'Tranche spend cap: $0.22, under the unchanged $1 lifetime cap',
        f'Targeted tests: {len(cases)} offline tests; {len(checks)} frozen preservation checks',
        f'Passed: {len(cases)}', f'Failed: {failed}',
        'RC1 changed: NO', '']
    (OUT/'OPTIMIZED_BETA_PREFLIGHT_REPORT.md').write_text('\n'.join(rows), encoding='utf-8')
    return status


if __name__ == '__main__':
    make()
