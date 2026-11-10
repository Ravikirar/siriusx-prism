"""Content-blind combined report; never dispatches, retries or changes a ledger."""
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import xml.etree.ElementTree as ET

import mini_run as base
import resume_run as run

HERE = Path(__file__).resolve().parent


def main():
    prior = run.verify_checkpoint()
    checks = base.verify_preservation()
    state_path = HERE/'run/state.json'
    state = json.loads(state_path.read_text()) if state_path.exists() else dict(
        stage='OPERATOR_START_PENDING', pairs=[], stop_reason=None, source=None)
    ops_path = HERE/'run/operations.json'
    ops = json.loads(ops_path.read_text()) if ops_path.exists() else []
    budget_path = HERE/'run/budget.json'
    budget = json.loads(budget_path.read_text()) if budget_path.exists() else json.loads((run.ORIGINAL/'run/budget.json').read_text())
    attempted, completed = run.counts(prior+ops)
    pairs = [row for row in state['pairs'] if row['completed']]
    gross = sum((Decimal(row['economics']['provider_gross_saving_usd']) for row in pairs), Decimal(0))
    net = sum((Decimal(row['economics']['modelled_net_usd']) for row in pairs), Decimal(0))
    input_cost = sum((Decimal(row['economics']['baseline_input_usd']) for row in pairs), Decimal(0))
    baseline = sum((Decimal(row['economics']['baseline_total_usd']) for row in pairs), Decimal(0))
    test_sources = (HERE/'targeted-tests.xml', HERE/'report-tests.xml')
    tests = list({(case.attrib['classname'],case.attrib['name']):case
        for path in test_sources if path.exists() for case in ET.parse(path).getroot().iter('testcase')}.values())
    failed = sum(case.find('failure') is not None or case.find('error') is not None for case in tests)
    skipped = sum(case.find('skipped') is not None for case in tests)
    success = (state['stage']=='PASSED' and state['source']=='LIVE_GEMINI_COUNT_TOKENS'
        and len(pairs)==3 and completed==6 and attempted<=7 and not failed and not skipped)
    availability = state.get('stop_reason')=='PROVIDER_TRANSIENT_503' and ops and ops[-1]['route']=='DIRECT'
    summary = dict(stage=state['stage'], success=success, original_503_classification='PROVIDER_TRANSIENT_503',
        exact_gate=state.get('stop_reason'), combined_generation_attempts=attempted,
        combined_generation_completions=completed, maximum_generation_attempts=7, maximum_generation_completions=6,
        completed_pairs=len(pairs), original_failed_reservation_usd='0.004395',
        gross_saving_usd=str(gross), gross_saving_percent=str(gross/input_cost*100) if input_cost else None,
        modelled_net_saving_usd=str(net), modelled_net_percent=str(net/baseline*100) if baseline else None,
        cache_economics='UNVERIFIED', tests_passed=len(tests)-failed-skipped, tests_failed=failed,
        tests_skipped=skipped, preservation_checks_passed=sum(checks.values()),
        budget=budget, rc1_changed=False, beta2_policy_changed=False, automatic_retries=0)
    (HERE/'summary.json').write_text(json.dumps(summary, indent=2)+'\n', encoding='utf-8')
    lines = ['# SiriusX Prism — manual mini-tranche continuation', '',
        f'State: **{state["stage"]}**. Exact gate: **{state.get("stop_reason") or "NONE_PENDING_OR_PASSED"}**.', '',
        'Original DIRECT HTTP 503: **PROVIDER_TRANSIENT_503**. This classification does not establish its root cause. '
        'It is a provider availability event, not an optimization, quality, cache or economics failure. '
        'Its evidence and full $0.004395 hold are retained unchanged below. No failed attempt is erased.', '',
        'Operator must manually start the separate one-use launcher. It authorizes exactly one replacement '
        'Pair A DIRECT, followed by its optimized match only on success, then B/C only after A passes. '
        'Combined hard caps: **7 attempted / 6 completed planned generations**, including the original failure. '
        'No automatic retries, deployment, frozen RC1 change, Beta.2 policy change or threshold changes.', '',
        'Each original/candidate pair is counted before DIRECT and counted again after DIRECT before optimized dispatch. '
        'Native originals must be <=3,300 and <4,096, with no cache reference, >=2,000 removals, unchanged privacy, '
        'quality/integrity, READY-only capacity, economic checks and 500 ms full-path limit. Any gate failure stops '
        'the sequence; no live raw/NO_OP substitute is sent to continue it. Count calls reserve zero inference dollars '
        'but consume unchanged shared admissions. Up to six new generations reserve at most $0.026370 in the retained '
        '$1 ledger. Failed/ambiguous holds stay charged against the cap.', '',
        'Gross saving uses native provider input differences at the retained configured $0.75/M input rate. '
        'Output/thought variation is priced separately at $3.75/M and receives no input-saving credit. Modeled net '
        'retains execution cost and actual latency penalty; its percentage uses unchanged baseline input plus equal '
        '512-output allowances. Cache economics remain UNVERIFIED; no cache-saving or invoice claim.', '',
        '| Aggregate | Value |', '|---|---:|']
    for key,value in summary.items():
        if key != 'budget': lines.append(f'| {key} | {value} |')
    for label in ('A','B','C'):
        row = next((row for row in state['pairs'] if row['pair']==label), None)
        lines += ['', f'## Pair {label}', '']
        if row is None:
            lines.append('Not completed. No matched-pair saving or live optimization result is established.')
        else:
            lines += [f'Nominal duplicate cohort {row["nominal_density"]}%; retained exact fixture density '
                f'{row["constructed_density"]}%. No new fixture resizing.', '', '| Field | Value |', '|---|---:|']
            direct = row['direct']
            for name,value in dict(input_tokens=direct['usage']['promptTokenCount'],
                    output_tokens=direct['usage']['candidatesTokenCount'], ttft_ms=direct['ttft_ms'],
                    total_latency_ms=direct['latency_ms'], status=direct['http_status']).items():
                lines.append(f'| DIRECT {name} | {value} |')
            if row['optimized']:
                opt = row['optimized']
                for name in ('original_provider_tokens','transformed_provider_tokens','actual_tokens_removed',
                        'actual_reduction_percent','optimization_ms','transform_ms','worker_ms','quality','integrity_quality',
                        'cache_state','fallback_action','ttft_ms','latency_ms','http_status','dispatched'):
                    lines.append(f'| SIRIUSX {name} | {opt.get(name,"UNVERIFIED")} |')
                for name,value in opt.get('usage',{}).items(): lines.append(f'| SIRIUSX usage {name} | {value} |')
            if row['economics']:
                for name,value in row['economics'].items(): lines.append(f'| Economics {name} | {value} |')
            lines.append(f'| Completed matched pair | {row["completed"]} |')
        relevant = [op for op in ops if op['pair']==label]
        if relevant:
            lines += ['', '| Route | HTTP | Completed | Native count | Latency ms | Error |', '|---|---:|---|---:|---:|---|']
            for op in relevant:
                lines.append(f'| {op["route"]} | {op["http_status"]} | {op["completed"]} | '
                    f'{op.get("provider_tokens")} | {op["latency_ms"]} | {op.get("error")} |')
    lines += ['', '## Retained budget', '', '```json', json.dumps(budget,indent=2), '```', '',
        '36 original targeted tests passed. The representative supervised mock benchmark remains 77.03 ms '
        '(transform 5.54 ms), with its Windows disposable SQLite cleanup warning preserved. The earlier full '
        'regression initially had two failures; unchanged focused reruns passed. No full calibration/suite was restarted.', '']
    if success:
        outcome = ['SIRIUSX PRISM', 'FIRST LIVE OPTIMIZATION: PASSED', '',
            f'VERIFIED LIVE PROVIDER SAVING: ${gross} ({summary["gross_saving_percent"]}%)', '',
            f'MODELLED LIVE NET SAVING: ${net} ({summary["modelled_net_percent"]}%)']
    elif availability:
        outcome = ['FIRST LIVE OPTIMIZATION: BLOCKED BY PROVIDER AVAILABILITY', 'PROVIDER AVAILABILITY BLOCKER']
    elif state['stage']=='OPERATOR_START_PENDING':
        outcome = ['MANUAL CONTINUATION: READY FOR OPERATOR START', 'FIRST LIVE OPTIMIZATION: NOT YET VERIFIED']
    else:
        outcome = ['FIRST LIVE OPTIMIZATION: BLOCKED', f'Gate: {state.get("stop_reason") or "INCOMPLETE"}.']
    lines += outcome
    original_report = (HERE/'ORIGINAL_503_REPORT.md').read_text(encoding='utf-8')
    report = '\n'.join(lines)+'\n\n# Preserved original 503 report (unchanged)\n\n'+original_report
    (HERE/'RESUME_REPORT.md').write_text(report,encoding='utf-8')
    (HERE.parent/'OPTIMIZED_MINI_TRANCHE_REPORT.md').write_text(report,encoding='utf-8')
    previous_beta = (HERE/'PRIOR_PRIVATE_BETA_REPORT.md').read_text(encoding='utf-8')
    (HERE.parent/'PRIVATE_BETA_REPORT_0.1.0-beta.1.md').write_text(report+
        '\n# Preserved prior private beta report\n\n'+previous_beta,encoding='utf-8')
    manifest = {path.relative_to(HERE).as_posix():sha256(path.read_bytes()).hexdigest()
        for path in HERE.rglob('*') if path.is_file() and path.suffix in ('.py','.ps1','.cmd','.md','.json','.xml')
        and path.name!='EVIDENCE_MANIFEST.json' and not any(part.startswith(('test-temp','__pycache__')) for part in path.parts)}
    (HERE/'EVIDENCE_MANIFEST.json').write_text(json.dumps(manifest,indent=2)+'\n',encoding='utf-8')
    print('\n'.join(outcome),flush=True)
    return summary


if __name__=='__main__': main()
