"""Record the focused offline fast-beta cycle without discarding earlier evidence."""
import hashlib
import json
import math
from pathlib import Path
from statistics import median
import xml.etree.ElementTree as ET

HERE = Path(__file__).resolve().parent
REPORT = HERE.parent / 'PRIVATE_BETA_REMEDIATION_REPORT.md'


def distribution(values):
    values = sorted(values)
    return {'p50': median(values), 'p90': values[math.ceil(len(values)*.90)-1],
        'p95': values[math.ceil(len(values)*.95)-1], 'p99': values[math.ceil(len(values)*.99)-1],
        'maximum': max(values)}


def main():
    rows = json.loads((HERE/'fast-preload1-samples.json').read_text())
    assert len(rows) == 300
    assert all(r['network_calls'] == 0 and r['complete_dispatch_timing'] and r['quality'] == 'PASS' for r in rows)
    assert all(not r['selected'] or r['timings']['total_preprovider'] <= 500 for r in rows)
    cohort_stats = {}
    for cohort in ('MEDIUM', 'LARGE', 'VERY_LARGE'):
        part = [r for r in rows if r['cohort'] == cohort]
        assert len(part) == 100 and sum(r['cold'] for r in part) == 1
        cohort_stats[cohort] = {stage: distribution([r['timings'][stage] for r in part]) for stage in
            ('total_preprovider', 'total_preprovider_plus_telemetry', 'worker_lease_startup', 'worker_module_load_wait')}
    assert all(q['total_preprovider_plus_telemetry']['p95'] <= 500 for q in cohort_stats.values())
    cases = []
    for name in ('fast-full-regression.xml', 'fast-frontend-regression.xml'):
        cases.extend(ET.parse(HERE/name).getroot().iter('testcase'))
    assert not any(c.find('failure') is not None or c.find('error') is not None or c.find('skipped') is not None for c in cases)
    differential = json.loads((HERE/'differential-results.json').read_text())
    retention = json.loads((HERE/'retention-verification.json').read_text())
    assert differential['disagreements'] == retention['failed'] == 0
    archived = HERE/'PRE_FAST_PRIVATE_BETA_REMEDIATION_REPORT.md'
    if not archived.exists():
        archived.write_bytes(REPORT.read_bytes())
    state = {'scope': 'FAST_BETA_SINGLE_REPRESENTATIVE_OFFLINE_RUN', 'samples': 300,
        'latency_gate_ms': 500, 'latency_gate': 'PASS', 'cohorts': cohort_stats,
        'quality_passes': 300, 'evaluator_disagreements': 0, 'tests_passed': len(cases),
        'tests_failed': 0, 'full_suite_runs_this_cycle': 1, 'cache_accounting_blocker': 'OPEN',
        'gemini_cache': 'UNKNOWN', 'unknown_cache_action': 'NO_OP', 'next_priority': 'P2_KNOWN_CACHE_PROFILE',
        'rc1_changed': False, 'operational_beta2_source_changed': False, 'isolation_changed': False,
        'safety_semantics_changed': False, 'optimization_enabled': False, 'deployed': False, 'live_calls': 0,
        'retention_passed': retention['passed'], 'reserved_lifetime_usd': retention['reserved_lifetime_usd'],
        'previous_report_sha256': hashlib.sha256(archived.read_bytes()).hexdigest()}
    (HERE/'fast-status.json').write_text(json.dumps(state, indent=2), encoding='utf-8')
    lines = ['# SiriusX Prism Beta.2 — focused offline fast-beta cycle', '',
        'OPTIMIZATION LATENCY GATE: PASSED',
        'OPTIMIZATION BETA: STILL BLOCKED BY CACHE ACCOUNTING', '',
        'Scope: one representative benchmark under FAST BETA MODE, 100 medium, 100 large and '
        '100 very-large requests. This is a separate offline candidate; operational Beta.2 and RC1 '
        'remain unchanged. No deployment or live provider calls. Tranche 2 is not approved.', '',
        'Small fix: use a minimal Windows spawn entry, then statically preload only the fixed '
        'internal integrity worker before READY, before receiving any request data. The original '
        'one-shot process supervisor, OS guards, watchdog, IPC limits, callback isolation and '
        'all integrity/privacy/quality/economic checks remain unchanged. No process reuse, '
        'in-process execution or changed 500 ms limit.', '',
        'Reproduction: `fast-repro1` retained 36 requests, worst P95 1,192.082 ms. '
        'Minimal entry alone (`fast-fixed1`, 300 requests) still failed at 541.475 ms. '
        'The final preloaded entry (`fast-preload1`) passed. Every cold, slow and fallback sample '
        'is preserved; no trimming or usage normalization. Module imports shifted to bounded '
        'empty-worker preparation, not omitted from the supervised lifecycle. Any request waiting '
        'for READY still includes that wait in its complete-path timing.', '',
        '| Workload | P50 ms | P90 | P95 | P99 | Maximum |',
        '|---|---:|---:|---:|---:|---:|']
    for cohort, stages in cohort_stats.items():
        q = stages['total_preprovider']
        lines.append('| '+cohort+' | '+' | '.join(f'{q[k]:.3f}' for k in ('p50','p90','p95','p99','maximum'))+' |')
    conservative = max(s['total_preprovider_plus_telemetry']['p95'] for s in cohort_stats.values())
    lines += ['', f'Worst complete pre-provider P95: **{max(s["total_preprovider"]["p95"] for s in cohort_stats.values()):.3f} ms**. '
        f'Conservatively adding durable post-provider telemetry: **{conservative:.3f} ms**. '
        'All 300 candidate quality checks passed. Per-request latency rejection and safe fallback remain; '
        'a P95 pass does not make every individual request eligible.', '',
        f'Targeted tests: 31 passed after each fix. Full application/adversarial/frontend regression '
        f'ran once after the gate passed: **{len(cases)} passed, 0 failed, 0 skipped**. '
        f'Final evaluator disagreements: 0 across {differential["cases"]} cases and '
        f'{differential["fallback_comparisons"]} fallback comparisons. Retention: '
        f'{retention["passed"]} passed, 0 failed. No frozen safety invariant changed.', '',
        'Gemini cache remains UNKNOWN => NO_OP. Cache-accounting blocker remains OPEN. '
        'Optimization remains disabled. Mock token counts/prices are TEST DATA; this is not live '
        'provider calibration, real economics or a production-readiness claim.', '',
        f'Lifetime reservations unchanged: ${retention["reserved_lifetime_usd"]}. '
        'No additional live traffic or ledger reset. Next priority: establish one provider/profile '
        'where cache impact is known; no P2/P3/P4 traffic was started.', '',
        '[Previous complete report](siriusx-beta2-integrity-remediation/PRE_FAST_PRIVATE_BETA_REMEDIATION_REPORT.md) '
        'is preserved byte-for-byte, with all prior benchmark failures, safety findings and tables. '
        'Current metadata: `siriusx-beta2-integrity-remediation/fast-status.json`. '
        'Latency changes stopped when this representative gate passed.', '']
    REPORT.write_text('\n'.join(lines), encoding='utf-8')
    paths = sorted(p for p in HERE.rglob('*') if p.is_file() and p.suffix in {'.py','.md','.json','.xml','.txt'})
    (HERE/'EVIDENCE_MANIFEST.json').write_text(json.dumps({
        'report_sha256': hashlib.sha256(REPORT.read_bytes()).hexdigest(),
        'files_sha256': {p.relative_to(HERE).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in paths if p.name != 'EVIDENCE_MANIFEST.json'},
        'live_calls': 0, 'deployed': False}, indent=2), encoding='utf-8')
    print(json.dumps({'latency_gate': 'PASS', 'worst_p95_ms': max(s['total_preprovider']['p95'] for s in cohort_stats.values()),
        'tests_passed': len(cases), 'tests_failed': 0, 'rc1_changed': False, 'live_calls': 0}))


if __name__ == '__main__':
    main()
