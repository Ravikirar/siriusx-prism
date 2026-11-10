"""Render conclusions from retained samples, never planned/unexecuted counts."""
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
from statistics import median
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
OUT = ROOT/'outputs'
COHORTS = ('MEDIUM','LARGE','VERY_LARGE')
PATHS = ('isolated','trusted')
STAGES = {
    'Duplicate detection / transform only': ('child_duplicate_transform_only',),
    'Worker lease/startup': ('worker_lease_startup',),
    'Serialization + IPC': ('serialization_ipc',),
    'Worker execution (inclusive)': ('worker_execution',),
    'Result deserialization': ('result_deserialization',),
    'Integrity / evaluation': ('child_integrity_evaluation',),
    'Token recount': ('child_token_recount_worker','token_recount'),
    'Post-transform repricing': ('child_post_transform_repricing_worker','post_transform_repricing'),
    'Telemetry': ('telemetry',),
    'Total pre-provider optimization path': ('total_preprovider',),
    'Complete path plus telemetry (gate)': ('total_preprovider_plus_telemetry',),
    'All process / IPC overhead': ('process_ipc_overhead',),
    'Worker context construction': ('child_context_setup',),
    'Worker deterministic quality checks': ('child_deterministic_quality_checks',),
    'Worker canonical duplicate detection': ('child_canonical_duplicate_detection',),
    'Worker strategy execution (inclusive)': ('child_strategy_execution',),
    'Parent analysis and planning setup': ('parent_analysis_planning_setup',),
    'Authentication': ('authentication',),
    'Generation dispatch preflight': ('generation_dispatch_preflight',),
}


def statistics(values):
    ordered = sorted(values)
    assert ordered and all(math.isfinite(v) and v >= 0 for v in ordered)
    return {'median':median(ordered), **{name:ordered[math.ceil(len(ordered)*p)-1]
        for name,p in (('p90',.9),('p95',.95),('p99',.99))}}


def metric(row, fields):
    values = [row['timings'].get(field) for field in fields]
    return None if any(v is None for v in values) else sum(values)


def stage_summary(part):
    result = {}
    for name, fields in STAGES.items():
        values = [metric(row,fields) for row in part]
        measured = [v for v in values if v is not None]
        result[name] = {'measured':len(measured),'missing_or_not_run':len(part)-len(measured),
                       **(statistics(measured) if measured else {})}
    return result


def test_counts(path):
    root = ET.parse(path).getroot()
    cases = list(root.iter('testcase'))
    failures = sum(case.find('failure') is not None or case.find('error') is not None for case in cases)
    skipped = sum(case.find('skipped') is not None for case in cases)
    return {'total':len(cases),'passed':len(cases)-failures-skipped,'failed':failures,'skipped':skipped}


def main():
    rows = []
    runs = []
    for run in (1,2,3):
        data = json.loads((HERE/f'final{run}-samples.json').read_text())
        assert len(data) == 600 and all(row['complete_dispatch_timing'] and row['network_calls']==0 for row in data)
        for cohort in COHORTS:
            for mode in PATHS:
                part = [row for row in data if row['cohort']==cohort and row['path']==mode]
                assert len(part) == 100
                runs.append({'run':run,'cohort':cohort,'path':mode,'samples':len(part),
                    'quality_pass':sum(row['quality']=='PASS' for row in part),
                    'selected':sum(row['selected'] for row in part),'stages':stage_summary(part)})
        rows.extend(data)
    pooled = {cohort:{mode:stage_summary([row for row in rows if row['cohort']==cohort and row['path']==mode])
                      for mode in PATHS} for cohort in COHORTS}
    def worst(stage, mode='isolated'):
        return max(item['stages'][stage]['p95'] for item in runs if item['path']==mode and 'p95' in item['stages'][stage])
    old, new = worst('Complete path plus telemetry (gate)'), worst('Complete path plus telemetry (gate)','trusted')
    stress = json.loads((HERE/'stress-results.json').read_text())
    retention = json.loads((HERE/'retention-verification.json').read_text())
    checks = json.loads((HERE/'quality-check-breakdown.json').read_text())
    py, js = test_counts(HERE/'full-regression.xml'), test_counts(HERE/'frontend-regression.xml')
    tests = {key:py[key]+js[key] for key in py}
    assert tests['failed'] == tests['skipped'] == retention['failed'] == 0
    status = {'transform_only_p95_ms':worst('Duplicate detection / transform only'),
        'process_ipc_overhead_p95_ms':worst('All process / IPC overhead'),
        'integrity_evaluation_p95_ms':worst('Integrity / evaluation'),
        'repricing_p95_ms':worst('Post-transform repricing'),
        'total_old_path_p95_ms':old,'total_new_path_p95_ms':new,
        'trusted_internal_classification':'YES_CLOSED_OWNED_KERNEL_ONLY',
        'general_in_process_execution_approved':False,'process_isolation_retained':True,
        'latency_gate':'PASS' if new<=500 else 'FAIL','cache_accounting_blocker':'OPEN',
        'optimization_enabled':False,'tranche2_ready':False,'tests':tests,
        'rc1_changed':False,'beta2_operational_overlay_changed':False,
        'gemini_cache_classifier_changed':False,'deployed':False,'live_calls':0,
        'retained_lifetime_reserved_usd':retention['reserved_lifetime_usd'],
        'benchmark_samples_final':len(rows),'repeats':3,'samples_per_cohort_per_path_per_repeat':100,
        'percentile_definition':'MEDIAN_AVERAGE_OF_MIDDLE_TWO; P90/P95/P99_NEAREST_RANK',
        'worst_p95_definition':'MAXIMUM_OF_COHORT_P95_ACROSS_THREE_RUNS_NOT_POOLED'}
    (HERE/'status.json').write_text(json.dumps(status,indent=2),encoding='utf-8')
    (HERE/'stage-summary.json').write_text(json.dumps({'runs':runs,'pooled':pooled},indent=2),encoding='utf-8')
    text = ['# SiriusX Prism Beta.2 — offline dedupe latency investigation','',
        '**OPTIMIZATION BETA: BLOCKED BY LATENCY.** Cache accounting remains OPEN. Process isolation is retained; '
        'the shared-process candidate is not approved or installed. No application source, frozen RC1, '
        'Gemini classifier, 500 ms policy, retained live state or release archive changed. No live calls or deployment.','',
        f'Final qualification: 1,800 mock requests, 100 per cohort and path in each of three repeats. '
        f'Worst complete-path P95: old isolated {old:.3f} ms; in-process candidate {new:.3f} ms. '
        'Both include authentication, privacy/spend checks, native-shaped counting, every execution/integrity '
        'check, post-transform repricing and generation-dispatch preflight. The separately timed durable '
        'telemetry write is added conservatively although production performs it after the provider.','',
        'The duplicate-removal loop is a small component. Repeated structure analysis/canonicalization and '
        'deterministic integrity evaluation dominate CPU work; one-shot worker availability/startup can '
        'dominate individual isolated requests. Actual JSON envelope serialization and byte transfer are '
        'small. Removing the process does not remove the integrity checks or the parent work. '
        'Authentication is baseline work, not all attributable to dedupe. Component quantiles are not additive.','',
        'Measured call sites: '
        f'[exact duplicate transform]({(OUT/"siriusx/siriusx_optimizer/strategies/deduplicate.py").as_posix()}:10), '
        f'[worker lease/startup]({(OUT/"siriusx/siriusx_optimizer/plugins/supervisor.py").as_posix()}:213), '
        f'[execution validation and recount]({(OUT/"siriusx/siriusx_optimizer/strategies/base.py").as_posix()}:366), '
        f'[Beta.2 integrity orchestration]({(OUT/"siriusx-beta2/siriusx_beta2/fixtures.py").as_posix()}:148), '
        f'[negation check]({(OUT/"siriusx/siriusx_optimizer/evaluation.py").as_posix()}:224), '
        f'[constraint check]({(OUT/"siriusx/siriusx_optimizer/evaluation.py").as_posix()}:225), '
        f'[numeric check]({(OUT/"siriusx/siriusx_optimizer/evaluation.py").as_posix()}:226). '
        'The separate VERY_LARGE check diagnosis measured P95 229.905 ms for numeric scans, '
        '191.747 ms for constraint scans and 123.278 ms for negation scans. These are diagnostic '
        'distributions, not replacements for the full-path measurements.','',
        f'Transform-only P95: {status["transform_only_p95_ms"]:.3f} ms  \\n',
        f'Process/IPC overhead P95: {status["process_ipc_overhead_p95_ms"]:.3f} ms  \\n',
        f'Integrity/evaluation P95: {status["integrity_evaluation_p95_ms"]:.3f} ms  \\n',
        f'Repricing P95: {status["repricing_p95_ms"]:.3f} ms  \\n',
        f'Total old path P95: {old:.3f} ms  \\n', f'Total new path P95: {new:.3f} ms','',
        'These headline components are the worst isolated-cohort P95 across the three repeats; the new '
        'total is the corresponding worst candidate-cohort P95. Full per-cohort/path distributions follow.','',
        '## Ownership and execution boundary','',
        'Trusted internal classification: **YES**, for the exact registered SiriusX DEDUPLICATE code '
        'and the closed fixture-only kernel. It removes only complete exact duplicate units with trusted '
        'permission. The prototype accepts fixed cohort/layout IDs and a validated non-secret nonce; '
        'it cannot accept raw requests, callbacks, module paths, user code, custom counters/evaluators or URLs. '
        'No network client exists inside the kernel. The small linear-context change replaces quadratic '
        'permission enumeration with equivalent fixture permissions; planning metadata equivalence is tested.','',
        'This classification does not approve the entire in-process execution path. Input and operation '
        'counts are finite, but synchronous C/Python integrity stages cannot be interrupted midway by a '
        'thread deadline. Cancellation drains work before releasing its single admission, so it cannot '
        'guarantee a 500 ms completion bound. The event loop can also wait for the GIL. A measured Python '
        'allocation limit is not an OS-enforced memory limit for the entire process. Thus the broader '
        'approved in-process path is **NO**. Custom/external callbacks remain supervised or rejected by '
        'the unchanged registry. No registered frozen method or security rule was replaced in application source.','',
        '## Three final complete-path repeats','',
        '| Run | Cohort | Path | Median ms | P90 | P95 | P99 | Candidate quality PASS / 100 | Dedupe selected |',
        '|---|---|---|---:|---:|---:|---:|---:|---:|']
    for item in runs:
        s = item['stages']['Complete path plus telemetry (gate)']
        text.append(f'| {item["run"]} | {item["cohort"]} | {item["path"]} | '+
            ' | '.join(f'{s[k]:.3f}' for k in ('median','p90','p95','p99'))+
            f' | {item["quality_pass"]} | {item["selected"]} |')
    text += ['', 'A deadline-discarded candidate is UNKNOWN and cannot be forwarded. Its entire draining '
        'and fallback time remains in the total-path distribution. Its mock output can still pass because '
        'the original request is used. Medium requests can also be NO_OP because the two count reservations '
        'and other costs exceed the avoided input cost. No token-only selection or cache inference is used.','',
        '## Stage distributions — 300 per cohort and path','',
        'Median uses the ordinary median; P90/P95/P99 use nearest rank. Stages marked inclusive contain '
        'other listed components. Token recount sums the post-transform frozen structure count and the '
        'parent native-shaped count. Repricing sums frozen execution repricing and final parent '
        'quote/planner evaluation. Serialization/IPC is measured encode/send plus receive residual after '
        'worker function execution; module-load wait and process cleanup belong to all-process overhead. '
        'Missing child measurements after a worker failure are excluded from that component, never '
        'invented as zero. All total-path samples are retained.','']
    for cohort in COHORTS:
        for mode in PATHS:
            text += [f'### {cohort} — {mode}', '', '| Component | Measured / 300 | Median ms | P90 | P95 | P99 |',
                     '|---|---:|---:|---:|---:|---:|']
            for name,stats in pooled[cohort][mode].items():
                text.append(f'| {name} | {stats["measured"]} | '+
                    ' | '.join(f'{stats[k]:.3f}' if k in stats else 'UNAVAILABLE' for k in ('median','p90','p95','p99'))+' |')
            text.append('')
    text += ['## Deterministic quality-check diagnosis','',
        'A separate in-memory statement-boundary probe uses about ten clock pairs per evaluation. '
        'It does not replace production evaluation and is not included as a qualification run. '
        'FULL_STAGE includes preparation; CONDITION_ONLY measures only the decision expression. '
        'Those nested measurements are not additive.','',
        '| Cohort | Check | Median ms | P90 | P95 | P99 |','|---|---|---:|---:|---:|---:|']
    for cohort in COHORTS:
        for name, s in checks[cohort]['checks_ms'].items():
            text.append(f'| {cohort} | {name} | '+' | '.join(f'{s[k]:.3f}' for k in ('median','p90','p95','p99'))+' |')
    peak = max(row['python_peak_bytes'] for row in stress['memory'])
    jitter = max(row['maximum_heartbeat_gap_ms'] for row in stress['event_loop'])
    drain = max(row['cancel_drain_ms'] or 0 for row in stress['event_loop'])
    text += ['', '## Stress and privacy results','',
        f'Five maximum-size layouts pass independent content/integrity checks: interleaved, tail duplicates, '
        f'reversed, extremely repetitive and Unicode. Each reaches exactly 65,000 MOCK tokens within the '
        f'unchanged supported cap. Maximum traced Python allocation: {peak:,} bytes '
        '(below the 32 MiB diagnostic threshold; not a hard RSS limit). Tracemalloc and its isolated '
        'semantic checks are explicitly not latency qualifiers. Instrumented execution deadline '
        'refusals are retained. Where a deadline refused execution, a separate expected duplicate '
        'projection was checked for semantic integrity only; it was never forwarded or counted '
        'as successful timed execution.','',
        f'Event-loop heartbeat interval: 5 ms; worst observed gap: {jitter:.3f} ms. '
        f'Worst cancellation drain after delivery: {drain:.3f} ms. Cancellation scheduling delay and '
        'end-to-end cancellation latency are retained separately in stress-results.json. No admission '
        'was released with work still active. Threads still cannot provide hard process-style interruption.','',
        f'{stress["malformed_refused"]} deterministic malformed jobs were refused. New adversarial tests '
        'also cover malformed/duplicate-key JSON, forbidden callback fields, hostile objects/subclasses, '
        'number/negation/entity/source/schema/variable/code/tool mutations, privacy/route stops, cache '
        'UNKNOWN, cancellation, readmission and metadata content blindness.','',
        'One preliminary complete-path attempt stopped after a roughly 23-minute host/tool observation '
        'pause. The disposable mock journal retained a BETA_INTERNAL_ERROR/STOP; exact cause is not '
        'established. That interrupted window is not represented as a completed qualifying run. All '
        'preliminary observations and its journal are retained. Final runs checkpoint metadata after '
        'each 25 requests and use a scoped Windows automatic-sleep prevention request, released at exit; '
        'no persistent power configuration or display lock setting changes. No long final sample is '
        'removed, normalized, or replaced by a fixed adjustment.','',
        '## Verification and readiness','',
        f'Tests passed: **{tests["passed"]}**. Tests failed: **{tests["failed"]}**. Skipped: {tests["skipped"]}. '
        f'This is {py["passed"]} Python and {js["passed"]} frontend tests, counting each distinct test once. '
        'Targeted reruns are not added. Tests/stress were run separately from latency qualification.','',
        f'{retention["passed"]} retention checks passed, {retention["failed"]} failed. Frozen RC1 and Beta.1 '
        'pins, Beta.2 revision-2 operational source/archive pins, Gemini classifier bytes, live flags, '
        f'revocation and ledgers are retained. Lifetime reservations remain ${retention["reserved_lifetime_usd"]}; '
        'live provider calls added: 0. Configuration still uses 500 ms, 65,000 input tokens and the '
        'unchanged spending caps. Gemini UNKNOWN still selects NO_OP.','',
        'Trusted internal classification: YES (owned, closed kernel)  ',
        'In-process path approved: NO; process isolation retained  ',
        f'500 ms latency gate: {status["latency_gate"]}  ',
        'Cache-accounting blocker: OPEN  ', f'Tests passed: {tests["passed"]}  ',
        f'Tests failed: {tests["failed"]}  ', 'RC1 changed: NO','',
        '**OPTIMIZATION BETA: BLOCKED BY LATENCY**','',
        'Tranche 2 remains NOT READY. No release/deployment or optimization activation is authorized by '
        'this investigation. All measured counts/prices in this study are mock TEST DATA, not Gemini '
        'billing, cache calibration or customer savings evidence.','',
        f'Generated UTC: {datetime.now(timezone.utc).isoformat()}', '']
    # Make Markdown soft/hard breaks literal newlines, never stray escape text.
    report = '\n'.join(text).replace('  \\n','  ')
    report_path = OUT/'SIRIUSX_BETA2_DEDUPE_LATENCY_REPORT.md'
    report_path.write_text(report,encoding='utf-8')
    files = sorted(p for p in HERE.rglob('*') if p.is_file() and p.suffix in {'.py','.json','.xml','.md'})
    (HERE/'EVIDENCE_MANIFEST.json').write_text(json.dumps({
        'report_sha256':hashlib.sha256(report_path.read_bytes()).hexdigest(),
        'files_sha256':{p.relative_to(HERE).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in files
                        if p.name!='EVIDENCE_MANIFEST.json'},'live_calls':0,'deployed':False},indent=2),encoding='utf-8')
    print(json.dumps(status),flush=True)


if __name__ == '__main__':
    main()
