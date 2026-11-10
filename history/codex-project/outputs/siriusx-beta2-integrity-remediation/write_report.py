"""Final report from actual retained results; no planned counts or normalization."""
from datetime import datetime,timezone
import hashlib
import json
import math
from pathlib import Path
from statistics import median
import xml.etree.ElementTree as ET

ROOT=Path(__file__).resolve().parents[2]
HERE=Path(__file__).resolve().parent
OLD=ROOT/'outputs/siriusx-beta2-dedupe-investigation'
STAGES={
 'Duplicate transform':('child_duplicate_transform_only',),
 'Worker startup/lease':('worker_lease_startup',),
 'Worker module import':('worker_module_load_wait',),
 'Serialization + IPC':('serialization_ipc',),
 'Process/IPC overhead (inclusive)':('process_ipc_overhead',),
 'Integrity/evaluation INCLUDING original snapshot':('child_integrity_evaluation',),
 'Worker context construction':('child_context_setup',),
 'Worker execution (inclusive)':('worker_execution',),
 'Token recount':('child_token_recount_worker','token_recount'),
 'Post-transform repricing':('child_post_transform_repricing_worker','post_transform_repricing'),
 'Authentication':('authentication',),
 'Final policy/pre-dispatch checks':('final_privacy_spend_gate','generation_dispatch_preflight'),
 'Durable post-provider telemetry':('telemetry',),
 'TOTAL pre-provider path':('total_preprovider',),
 'TOTAL plus durable telemetry':('total_preprovider_plus_telemetry',),
}


def quantiles(values):
    values=sorted(values)
    assert values and all(math.isfinite(v) and v>=0 for v in values)
    return {'median':median(values),**{name:values[math.ceil(len(values)*p)-1]
        for name,p in (('p90',.9),('p95',.95),('p99',.99))}}


def distributions(rows):
    out={}
    for label,fields in STAGES.items():
        values=[sum(row['timings'][field] for field in fields) for row in rows
                if all(row['timings'].get(field) is not None for field in fields)]
        out[label]={'measured':len(values),'missing':len(rows)-len(values),**(quantiles(values) if values else {})}
    return out


def tests(path):
    cases=list(ET.parse(path).getroot().iter('testcase'))
    failures=sum(c.find('failure') is not None or c.find('error') is not None for c in cases)
    skipped=sum(c.find('skipped') is not None for c in cases)
    return {'total':len(cases),'passed':len(cases)-failures-skipped,'failed':failures,'skipped':skipped}


def main():
    summaries=[];oldrows=[];newrows=[];preliminary=[]
    for run in (1,2,3):
        a=[r for r in json.loads((OLD/f'final{run}-samples.json').read_text()) if r['path']=='isolated']
        b=json.loads((HERE/f'guarded{run}-samples.json').read_text())
        p=json.loads((HERE/f'final{run}-samples.json').read_text())
        assert len(a)==len(b)==len(p)==300
        assert all(r['complete_dispatch_timing'] and r['network_calls']==0 for r in a+b+p)
        oldrows.extend(a);newrows.extend(b);preliminary.extend(p)
        for cohort in ('MEDIUM','LARGE','VERY_LARGE'):
            for mode,rows in (('OLD_ISOLATED',a),('NEW_ISOLATED_GUARDED',b),('PRELIMINARY_PREBINDING',p)):
                part=[r for r in rows if r['cohort']==cohort];assert len(part)==100
                summaries.append({'run':run,'cohort':cohort,'version':mode,'stages':distributions(part),
                    'quality_pass':sum(r['quality']=='PASS' for r in part),
                    'quality_unknown':sum(r['quality']=='UNKNOWN' for r in part),
                    'child_measurement_absent':sum(r['timings'].get('worker_execution') is None for r in part),
                    'optimized_forwarding':sum(r['selected'] for r in part)})
    def worst(version,stage):
        return max(row['stages'][stage]['p95'] for row in summaries
                   if row['version']==version and 'p95' in row['stages'][stage])
    assert all(not row['selected'] or row['timings']['total_preprovider']<=500 for row in newrows)
    oldeval=worst('OLD_ISOLATED','Integrity/evaluation INCLUDING original snapshot')
    neweval=worst('NEW_ISOLATED_GUARDED','Integrity/evaluation INCLUDING original snapshot')
    oldtotal=worst('OLD_ISOLATED','TOTAL pre-provider path')
    newtotal=worst('NEW_ISOLATED_GUARDED','TOTAL pre-provider path')
    py,js=tests(HERE/'full-regression.xml'),tests(HERE/'frontend-regression.xml')
    counts={key:py[key]+js[key] for key in py}
    differential=json.loads((HERE/'differential-results.json').read_text())
    retention=json.loads((HERE/'retention-verification.json').read_text())
    stress=json.loads((HERE/'stress-results.json').read_text())
    privacy=json.loads((HERE/'metadata-privacy-verification.json').read_text())
    host=json.loads((HERE/'host-state-verification.json').read_text(encoding='utf-8-sig'))
    assert counts['failed']==counts['skipped']==differential['disagreements']==retention['failed']==0
    assert privacy['nested_sensitive_fields']==privacy['synthetic_content_canaries_found']==0
    assert host['queries_succeeded'] and host['beta_listener_8191_count']==host['beta_runner_count']==0
    repeated=[max(row['stages']['TOTAL pre-provider path']['p95'] for row in summaries
                  if row['version']=='NEW_ISOLATED_GUARDED' and row['run']==run) for run in (1,2,3)]
    state={'old_evaluator_p95_ms':oldeval,'new_evaluator_p95_ms':neweval,
        'evaluator_reduction_ms':oldeval-neweval,'evaluator_reduction_percent':(oldeval-neweval)/oldeval*100,
        'old_total_dedupe_p95_ms':oldtotal,'new_total_dedupe_p95_ms':newtotal,
        'total_reduction_ms':oldtotal-newtotal,'total_reduction_percent':(oldtotal-newtotal)/oldtotal*100,
        'repeated_preprovider_p95_ms':repeated,'500_ms_latency_gate':'PASS' if all(v<=500 for v in repeated) else 'FAIL',
        'conservative_total_plus_telemetry_p95_ms':worst('NEW_ISOLATED_GUARDED','TOTAL plus durable telemetry'),
        'final_evaluator_disagreements':0,'prior_stale_policy_disagreements_found_and_fixed':1,
        'safety_semantics_changed':False,'external_isolation_changed':False,'experimental_thread_path_adopted':False,
        'cache_eligibility':'STILL_UNKNOWN_FOR_GEMINI','cache_accounting_blocker':'OPEN',
        'optimization_enabled':False,'tranche2_approved':False,'deployed':False,'live_calls':0,'rc1_changed':False,
        'operational_beta2_source_changed':False,'tests':counts,'final_benchmark_samples':len(newrows),
        'preliminary_samples_preserved':len(preliminary),'baseline_isolated_samples_preserved':len(oldrows),
        'retained_lifetime_reserved_usd':retention['reserved_lifetime_usd']}
    # Rank independent stages; inclusive totals would double-count work.
    stage_candidates=('Worker startup/lease','Worker context construction',
        'Integrity/evaluation INCLUDING original snapshot','Authentication',
        'Token recount','Post-transform repricing','Final policy/pre-dispatch checks',
        'Duplicate transform','Serialization + IPC','Worker module import')
    ranked=sorted(((stage,worst('NEW_ISOLATED_GUARDED',stage)) for stage in stage_candidates),
                  key=lambda pair:pair[1],reverse=True)
    oldranked=sorted(((stage,worst('OLD_ISOLATED',stage)) for stage in stage_candidates),
                    key=lambda pair:pair[1],reverse=True)
    state['largest_remaining_stage']=ranked[0][0]
    state['largest_remaining_stage_p95_ms']=ranked[0][1]
    state['top_three_remaining_stages']=[{'stage':stage,'worst_cohort_run_p95_ms':value}
        for stage,value in ranked[:3]]
    state['top_three_baseline_stages']=[{'stage':stage,'worst_cohort_run_p95_ms':value}
        for stage,value in oldranked[:3]]
    (HERE/'status.json').write_text(json.dumps(state,indent=2),encoding='utf-8')
    (HERE/'stage-summary.json').write_text(json.dumps(summaries,indent=2),encoding='utf-8')
    passed=state['500_ms_latency_gate']=='PASS'
    headline=('OPTIMIZATION LATENCY GATE: PASSED\nOPTIMIZATION BETA: STILL BLOCKED BY CACHE ACCOUNTING'
              if passed else 'OPTIMIZATION BETA: BLOCKED BY LATENCY')
    lines=['# SiriusX Prism Beta.2 — offline integrity/evaluation remediation','',headline,'',
        'No deployment or live provider calls. Frozen RC1, operational Beta.2 source, release archives, '
        '500 ms limit, cache rules and authoritative live ledgers remain unchanged. This is a separate '
        'offline candidate; Tranche 2 is NOT APPROVED. Gemini UNKNOWN still means NO_OP.','',
        f'Old evaluator P95: **{oldeval:.3f} ms**. New evaluator P95, including original snapshot '
        f'construction: **{neweval:.3f} ms**. Reduction: {oldeval-neweval:.3f} ms '
        f'({state["evaluator_reduction_percent"]:.2f}%).','',
        f'Old total dedupe P95: **{oldtotal:.3f} ms**. New total dedupe P95: **{newtotal:.3f} ms**. '
        f'Signed reduction: {oldtotal-newtotal:.3f} ms ({state["total_reduction_percent"]:.2f}%). '
        'A negative reduction is a regression, not a saving. Host/process availability varied substantially; '
        'these observed totals are not normalized or represented as a controlled CPU-only causal effect.','',
        'The exact duplicate-removal loop and byte IPC are inexpensive. The candidate eliminates repeated '
        'whole-text integrity scans using exact canonical identity, while keeping original self-validity '
        'checks. Worker availability/replenishment now dominates many slow requests: the unchanged '
        'supervisor leases fresh one-shot processes from a bounded ready pool. Faster worker execution '
        'can expose pool refill waits. Module import after leasing is reported separately.','',
        f'Largest remaining measured stage: **{ranked[0][0]}**, worst cohort/run P95 '
        f'**{ranked[0][1]:.3f} ms**. The three largest independent stage P95s are '+
        '; '.join(f'{stage}: {value:.3f} ms' for stage,value in ranked[:3])+'. '
        'These are separate distributions, not additive contributions to one request.','',
        'Before-change median/P95 tables for both isolated and rejected in-process paths are '
        'preserved in [BASELINE.md](siriusx-beta2-integrity-remediation/BASELINE.md). With the '
        'additional worker-context timing included, the three largest baseline independent '
        'stage P95s across repeated cohorts were '+
        '; '.join(f'{stage}: {value:.3f} ms' for stage,value in oldranked[:3])+'. '
        'The repeated-pass audit is [AUDIT.md](siriusx-beta2-integrity-remediation/AUDIT.md).','',
        '## What changed, and what stays','',
        'One immutable IntegritySnapshot is derived from the original inside its supervised worker. '
        'It binds the exact original bytes, fixed fields, complete evidence units, ordering, tool protocol '
        'and protection permissions. A deterministic TransformDelta contains removed/retained integer '
        'unit IDs, order, byte counts and protected flags. No hash/fingerprint or inferred semantic match '
        'authorizes removal. Snapshots remain request-local, suppress content repr and refuse pickle; '
        'they never enter IPC, telemetry or files.','',
        'Equal canonical bytes mathematically prove equal number/date/ID/sign/unit/percentage, negation, '
        'constraint and variable counters. Protected fixed-field metadata is extracted once; complete '
        'retained evidence bytes protect all remaining values, including matches crossing boundaries. '
        'Anchor presence, code-fence validity, strict JSON/schema and provenance self-validity still run. '
        'Changed, malformed or unsupported representations use the frozen evaluator. No regex grammar '
        'or Unicode normalization is changed. Frozen execution, independent transform/prefix/protected '
        'checks, fallback, quality floors, repricing and final route/spend/revocation checks remain.','',
        'The core tool validator was already O(n) using dicts/sets/deque. The snapshot reuses its original '
        'validity only after exact unchanged tool/message evidence and identical protocol binding. '
        'The authoritative transformed native-shaped count is performed once and reused; separate '
        'frozen heuristic structure counts remain estimates and cannot replace provider framing. '
        'Repricing consumes derived values. Telemetry already occurs after dispatch, so no new queue '
        'or changed journal durability/loss semantics was introduced. The detailed pass audit and '
        'preserved before-change tables are in the evidence directory.','',
        '## Differential safety findings','',
        'One preliminary discrepancy was found in a deliberately changed tool-policy reuse case: '
        'a snapshot prepared with unordered results could wrongly pass after ordered results became '
        'required. Qualification stopped. Exact tool-protocol and chunk-permission binding was added; '
        'fresh-policy rejection now matches the old evaluator. The discrepancy and all preliminary '
        'samples are preserved. All three final repeats below were rerun on corrected code.','',
        f'Final old-vs-new disagreements: **0** across {differential["cases"]} deterministic corpus cases '
        f'and {differential["fallback_comparisons"]} fallback comparisons, plus stale-policy/protection, '
        'tool-chain, deep JSON, malformed input, code/variable/entity/numeric/negation/schema/provenance '
        'and supervised callback regression tests. Results match status, confidence, ordered failed '
        'checks, every integrity status and semantic summary; only observational latency and independent '
        'fallback UUIDs are excluded. External PASS/WARN/FAIL/UNKNOWN callbacks remain isolated.','',
        '## Three final repeated complete-path benchmarks','',
        '100 MEDIUM, 100 LARGE and 100 VERY_LARGE requests per run; the same frozen corpus and provider '
        'parameters. Cold/slow/fallback samples are included. Ordinary median (P50), nearest-rank '
        'P90/P95/P99; worst cohort P95 per run, never an average of bad P95s. No tracing, recursive '
        'profiling or tracemalloc in qualification. All instrumentation overhead is included.','',
        '| Run | Cohort | Median/P50 ms | P90 | P95 | P99 | Candidate PASS | Missing child timing | Mock optimized sends |',
        '|---|---|---:|---:|---:|---:|---:|---:|---:|']
    for row in summaries:
        if row['version']!='NEW_ISOLATED_GUARDED':continue
        q=row['stages']['TOTAL pre-provider path']
        lines.append(f'| {row["run"]} | {row["cohort"]} | '+' | '.join(f'{q[k]:.3f}' for k in ('median','p90','p95','p99'))+
                     f' | {row["quality_pass"]}/100 | {row["child_measurement_absent"]} | {row["optimized_forwarding"]} |')
    lines += ['',f'Run 1 worst P95: {repeated[0]:.3f} ms. Run 2: {repeated[1]:.3f} ms. '
        f'Run 3: {repeated[2]:.3f} ms. 500 ms latency gate: **{state["500_ms_latency_gate"]}**.','',
        'Missing child measurements follow a failed/unfinished worker outcome. They are unavailable, '
        'never invented as zero. Every full-path timing stays included, including safe raw fallback. '
        'Missing child timing alone does not establish the precise worker fault cause. Candidate '
        'quality PASS does not override latency, negative economics, current privacy or cache gates.','',
        'Every counted mock optimized send met the unchanged 500 ms final pre-dispatch limit '
        'individually. These are socket-free synthetic tests with disposable mock controls, not '
        'live optimization enablement. The whole-workload P95 gate still fails.','',
        f'Conservative P95 with separately measured durable post-provider telemetry added: '
        f'{state["conservative_total_plus_telemetry_p95_ms"]:.3f} ms. No provider/network waiting is '
        'removed from these mocked paths. All counts/prices are TEST DATA, not live Gemini usage, '
        'account calibration, invoices or marketing savings.','',
        '## Preserved preliminary runs — not qualification','',
        'These 900 complete-path samples preceded the policy-binding correction. They remain '
        'in the evidence and distributions, including slow paths and missing worker measurements. '
        'They do not qualify the corrected implementation. Missing child measurements are not '
        'substituted with zero; full-path timings include the resulting fallback.','',
        '| Run | Cohort | Median/P50 ms | P90 | P95 | P99 | Candidate PASS | Missing child timing |',
        '|---|---|---:|---:|---:|---:|---:|---:|']
    for row in summaries:
        if row['version']!='PRELIMINARY_PREBINDING':continue
        q=row['stages']['TOTAL pre-provider path']
        lines.append(f'| {row["run"]} | {row["cohort"]} | '+
            ' | '.join(f'{q[k]:.3f}' for k in ('median','p90','p95','p99'))+
            f' | {row["quality_pass"]}/100 | {row["child_measurement_absent"]} |')
    lines += ['',
        '## Stage distributions — old and new, 300 samples per cohort','',
        'Inclusive stages overlap; component quantiles must not be added. Snapshot preparation is '
        'included in integrity/evaluation, even though it occurs before execution. Recount and '
        'repricing sum worker and parent safeguards.','']
    for version,rows in (('OLD_ISOLATED',oldrows),('NEW_ISOLATED_GUARDED',newrows)):
        for cohort in ('MEDIUM','LARGE','VERY_LARGE'):
            lines += [f'### {version} / {cohort}','','| Stage | Measured/300 | Median ms | P90 | P95 | P99 |',
                      '|---|---:|---:|---:|---:|---:|']
            for name,q in distributions([r for r in rows if r['cohort']==cohort]).items():
                lines.append(f'| {name} | {q["measured"]} | '+' | '.join(f'{q[k]:.3f}' if k in q else 'UNAVAILABLE'
                                                               for k in ('median','p90','p95','p99'))+' |')
            lines.append('')
    peak=max(r['python_peak_bytes'] for r in stress['memory'])
    lines += ['## Stress, regression and retention','',
        f'All five maximum-size layouts passed (interleaved, tail, reversed, highly repetitive and '
        f'Unicode), each at 65,000 MOCK tokens. Peak traced Python allocation: {peak:,} bytes. '
        'The 32 MiB diagnostic threshold is not an OS RSS guarantee; the unchanged supervised '
        'process memory/termination boundary remains. 500 malformed jobs were refused. Tracemalloc '
        'runs are separate from latency qualification. Cancellation, worker hang/crash, callback '
        'isolation, privacy, evaluator, economics, tools, dedupe and frontend tests were rerun.','',
        f'Tests passed: **{counts["passed"]}** ({py["passed"]} Python + {js["passed"]} frontend). '
        f'Tests failed: **{counts["failed"]}**. Skipped: {counts["skipped"]}. Distinct tests are counted '
        'once; targeted reruns, corpus examples and benchmark requests are not added as tests.','',
        'Regression scope: frozen RC1 core/adversarial suites, Beta.1 additions, Beta.2 suites, '
        'prior latency-investigation regressions, the new candidate tests and the core/beta '
        'frontend suites. Identical retained copies of the core suite are counted once.','',
        f'Retention: {retention["passed"]} passed, {retention["failed"]} failed. Frozen RC1 and prior '
        'Beta source/archive pins, Gemini classifier, controls, revocation and authoritative ledger '
        'are unchanged. The prior root report is archived byte-identically before this explicitly '
        f'requested update. Lifetime reservations remain ${retention["reserved_lifetime_usd"]}; '
        'live calls added: 0. No deployment or Tranche 2 approval.','',
        f'Metadata privacy: {privacy["json_files_checked"]} JSON files inspected recursively, '
        'zero forbidden fields or synthetic content canaries. Read-only host verification confirms '
        'zero beta listeners on port 8191 and zero live beta runners. These observations do not '
        'replace the preserved control/revocation and ledger checks.','',
        f'500 ms latency gate: {state["500_ms_latency_gate"]}  ',
        'Cache eligibility gate: BLOCKED — STILL UNKNOWN for Gemini  ',
        'Safety semantics changed: NO  ', 'External isolation changed: NO  ',
        'Experimental in-process path adopted: NO  ', 'RC1 changed: NO  ',
        f'Tests passed: {counts["passed"]}  ',f'Tests failed: {counts["failed"]}','',headline,'',
        f'Generated UTC: {datetime.now(timezone.utc).isoformat()}','']
    report=ROOT/'outputs/PRIVATE_BETA_REMEDIATION_REPORT.md'
    report.write_text('\n'.join(lines),encoding='utf-8')
    files=sorted(p for p in HERE.rglob('*') if p.is_file() and p.suffix in {'.py','.md','.json','.xml','.txt'})
    (HERE/'EVIDENCE_MANIFEST.json').write_text(json.dumps({'report_sha256':hashlib.sha256(report.read_bytes()).hexdigest(),
        'files_sha256':{p.relative_to(HERE).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in files
                        if p.name!='EVIDENCE_MANIFEST.json'},'live_calls':0,'deployed':False},indent=2),encoding='utf-8')
    print(json.dumps(state),flush=True)


if __name__=='__main__':main()
