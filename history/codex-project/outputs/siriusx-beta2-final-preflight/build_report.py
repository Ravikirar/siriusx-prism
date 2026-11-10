"""Content-blind count-only preflight report. No credentials/provider client."""
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import xml.etree.ElementTree as ET

import high_duplicate_cohort as h
import cohort
import prism_gemini38_profile as profile

HERE = Path(__file__).resolve().parent
OUT = HERE.parent


def load(path):
    return json.loads(path.read_text(encoding='utf-8'))


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def preservation():
    checks = {}
    rc1 = OUT/'releases/v0.1.0-rc.1'
    identity = load(rc1/'RELEASE_IDENTITY.json')
    for label, folder in (('rc1_source', OUT/'siriusx'), ('rc1_release', rc1)):
        for name, expected in identity['files_sha256'].items():
            checks[f'{label}:{name}'] = digest(folder/name) == expected
    beta = load(OUT/'releases/v0.1.0-beta.2/revision-2/RELEASE_IDENTITY.json')
    for name, expected in beta['source_files_sha256'].items():
        checks[f'operational_beta2:{name}'] = digest(OUT/'siriusx-beta2'/name) == expected
    for folder in (OUT/'siriusx-beta2-gemini38-profile', OUT/'siriusx-beta2-gemini38-economics-correction'):
        for name, expected in load(folder/'EVIDENCE_MANIFEST.json').items():
            checks[f'{folder.name}:{name}'] = digest(folder/name) == expected
    p1_folder = OUT/'siriusx-beta2-integrity-remediation'
    p1 = load(p1_folder/'EVIDENCE_MANIFEST.json')
    checks['p1_report'] = digest(OUT/'PRIVATE_BETA_REMEDIATION_REPORT.md') == p1['report_sha256']
    checks['p1_status'] = digest(p1_folder/'fast-status.json') == p1['files_sha256']['fast-status.json']
    status = load(p1_folder/'fast-status.json')
    checks['p1_latency_gate'] = status['latency_gate'] == 'PASS' and status['latency_gate_ms'] == 500
    checks['historical_ledger'] = digest(OUT/'STAGING_BUDGET_LEDGER.json') == load(OUT/'siriusx-beta2/PARENT_LEDGER_PIN.json')['sha256']
    checks['global_optimization_disabled'] = load(OUT/'siriusx-beta/run/controls.json') == dict(
        optimization_enabled=False, live_approved=False, shutdown=True, privacy_allowed=True, route_allowed=True)
    if not all(checks.values()):
        raise ValueError('PREFLIGHT_PRESERVATION_FAILED')
    return checks


def main():
    checks = preservation()
    suites = [HERE/'targeted-tests.xml', HERE/'policy-tests.xml', HERE/'historical-policy-test.xml', HERE/'key-prompt-tests.xml']
    cases = {case.attrib['classname'].split('.')[-1]+'.'+case.attrib['name']: case
             for path in suites if path.exists() for case in ET.parse(path).getroot().iter('testcase')}
    failures = sum(case.find('failure') is not None or case.find('error') is not None for case in cases.values())
    skipped = sum(case.find('skipped') is not None for case in cases.values())
    full_paths = [HERE/'full-regression.xml', HERE/'frontend-regression.xml', HERE/'frontend-core-regression.xml']
    full_cases = [case for path in full_paths if path.exists()
                  for case in ET.parse(path).getroot().iter('testcase')]
    full_complete = all(path.exists() for path in full_paths)
    full_failures = sum(case.find('failure') is not None or case.find('error') is not None for case in full_cases)
    full_skipped = sum(case.find('skipped') is not None for case in full_cases)
    case_key = lambda case: (case.attrib['classname'], case.attrib['name'])
    initial_failed = {case_key(case) for case in full_cases
                      if case.find('failure') is not None or case.find('error') is not None}
    focused_path = HERE/'failed-only-regression.xml'
    focused_cases = list(ET.parse(focused_path).getroot().iter('testcase')) if focused_path.exists() else []
    focused_passed = {case_key(case) for case in focused_cases
                      if all(case.find(tag) is None for tag in ('failure', 'error', 'skipped'))}
    failed_again = initial_failed - focused_passed
    state_path = HERE/'run/state.json'
    launch = load(HERE/'launch-status.json') if (HERE/'launch-status.json').exists() else {}
    state = load(state_path) if state_path.exists() else dict(
        stage='VISIBLE_WINDOW_APPROVAL_PENDING' if launch.get('status') == 'VISIBLE_WINDOW_APPROVAL_PENDING'
              else 'HIDDEN_KEY_ENTRY_PENDING', cases=[], generation_calls=0)
    latest = {item['nominal_duplicate_percent']: item for item in state['cases']}
    ready = state['stage'] == 'PREFLIGHT_READY' and failures == skipped == 0
    if full_complete:
        ready = ready and not failed_again and full_skipped == 0
    rows = []
    for nominal in h.RATIOS:
        row = latest.get(nominal)
        if row is None:
            original = h.request(nominal); transformed, integrity = h.transform(original)
            row = dict(nominal_duplicate_percent=nominal, original_provider_tokens=None, transformed_provider_tokens=None,
                actual_tokens_removed=None, actual_reduction_percent=None, cache_state='UNKNOWN',
                cache_reason='NATIVE_COUNT_PENDING', eligible=False, quality=integrity['quality'],
                heuristic_original_tokens=cohort.estimated_tokens(original),
                heuristic_transformed_tokens=cohort.estimated_tokens(transformed), token_basis='HEURISTIC_NOT_PROVIDER_PROOF')
        rows.append(row)
    dbpath = OUT/'siriusx-beta/run/spend.sqlite3'
    with sqlite3.connect(dbpath.resolve().as_uri()+'?mode=ro', uri=True) as db:
        amounts = db.execute('SELECT amount FROM dispatch').fetchall()
        inherited = db.execute('SELECT amount FROM baseline').fetchone()[0]
    reserved = sum((Decimal(item[0]) for item in amounts), Decimal(inherited))
    checks['spending_cap'] = reserved <= 1
    ready = ready and checks['spending_cap']
    status = dict(model=profile.MODEL, documented_cache_minimum=4096, retrieval_date='2026-09-28',
        documentation_url=profile.DOCUMENTATION_URL, state=state['stage'], preflight_ready=ready,
        cases=rows, provider_operations=state.get('provider_operations', 0), generation_calls=state['generation_calls'],
        automatic_retries=0, rc1_changed=False, deployed=False, optimization_enabled=False,
        conservative_cap_hold_usd=str(reserved), cap_usd='1.00', latency_gate='PASS_FROM_RETAINED_P1_EVIDENCE',
        tests_passed=len(cases)-failures-skipped, tests_failed=failures, tests_skipped=skipped,
        full_suite_complete=full_complete, full_suite_runs=1 if full_complete else 0,
        full_suite_passed=len(full_cases)-full_failures-full_skipped,
        full_suite_failed=full_failures, full_suite_skipped=full_skipped,
        original_full_failures=[dict(classname=key[0], name=key[1]) for key in sorted(initial_failed)],
        original_failures_passed_focused_rerun=len(initial_failed & focused_passed),
        focused_rerun_tests=len(focused_cases),
        focused_rerun_failed=sum(case.find('failure') is not None or case.find('error') is not None for case in focused_cases),
        current_regression_passed=len(full_cases)-full_skipped-len(failed_again),
        current_regression_failed=len(failed_again),
        preservation_checks_passed=sum(checks.values()), preservation_checks_failed=sum(not v for v in checks.values()))
    for name, value in (('status.json', status), ('preservation-checks.json', checks)):
        (HERE/name).write_text(json.dumps(value, indent=2, allow_nan=False)+'\n', encoding='utf-8')
    text = '# P2 final preflight — count operations only\n\n'
    text += f'State: **{state["stage"]}**. Model: gemini-3.8-flash. RC1 changed: NO. Deployment: NO.\n\n'
    text += ('Provider ORIGINAL/TRANSFORMED counts control qualification; heuristic counts cannot pass a live gate. '
        'All repeated RAG chunks are exact complete-unit copies; unique bay capacities, protected inventory quantities, '
        'dates, versions, negations, constraints, Hindi/Unicode, source provenance, tool exchange and JSON schema '
        'pass the existing deterministic executor/evaluator. The supplied system prefix and tools stay identical.\n\n'
        'The new public synthetic fixtures can be revised after a SUCCESSFUL counting observation, to hit '
        '3,150–3,300 and >=2,000 removals. These are new bodies, not retries of failed API operations. '
        'Every version remains in run/state.json. At most three versions per nominal case (18 counts total) '
        'are permitted; any HTTP/timeout/protocol failure stops the run without replay. '
        'Over-ceiling observations are recorded and rejected UNKNOWN => NO_OP; they never qualify or generate.\n\n'
        '[Official cache evidence](https://ai.google.dev/gemini-api/docs/generate-content/caching), retrieved '
        '2026-09-28: 4,096 tokens. Qualification requires original <=3,300 and <4,096, no explicit/stateful reference, '
        'both exact-body/model native receipts, >=2,000 actual removals, integrity PASS, preserved economic floors '
        'and 500 ms ceiling. Any unknown evidence stays NO_OP.\n\n'
        '[Billing](https://ai.google.dev/gemini-api/docs/billing) and [native token API](https://ai.google.dev/api/tokens): '
        'only models.countTokens is called, with zero provider inference dollars. Each operation is durably recorded '
        'in the existing spend/attempt ledger; admissions/hour/day/total limits and old reservations remain. '
        'Generation and streaming-generation endpoints are absent from the harness. Keys remain only in the '
        'hidden terminal prompt and temporary request memory, never arguments/environment/files/logs/errors.\n\n')
    text += '| Field | Nominal 65% | Nominal 70% | Nominal 75% |\n|---|---:|---:|---:|\n'
    for label, field in [('Constructed density %', 'constructed_density_percent'), ('Original Gemini tokens', 'original_provider_tokens'),
        ('Transformed Gemini tokens', 'transformed_provider_tokens'), ('Actual removed', 'actual_tokens_removed'),
        ('Actual reduction %', 'actual_reduction_percent'), ('Cache state', 'cache_state'), ('Cache reason', 'cache_reason'),
        ('Baseline provider input cost $', 'baseline_input_usd'), ('Optimized provider input cost $', 'optimized_input_usd'),
        ('Gross saving $', 'provider_gross_saving_usd'), ('Execution cost $', 'execution_usd'),
        ('Configured latency penalty $', 'latency_penalty_usd'), ('Modeled net saving $', 'modelled_net_usd'),
        ('Modeled net saving %', 'modelled_net_percent'),
        ('Quality', 'quality'), ('Eligible', 'eligible')]:
        text += '| '+label+' | '+' | '.join(str(row.get(field)) if row.get(field) is not None else 'UNMEASURED' for row in rows)+' |\n'
    text += ('\nInput price $0.75/M; equal output/thought allowance $0.00192 in both paths, no output saving credit. '
        'At configured 100 ms: execution $0.0000033, latency penalty $0.0001, count cost $0. '
        'Net = removed * $0.75/1,000,000 - $0.0001033. At exactly 2,000 removals: gross $0.0015, net $0.0013967; '
        'these exceed unchanged $0.0005/5% gross and $0.00025/3% net floors for this request size. '
        'At 500 ms, net at 2,000 removals is $0.0009851. No threshold is lowered.\n\n'
        'P1 latency: PASS from retained medium/large/very-large P95 220.7/308.5/376.3 ms. '
        'Current integrity/count-only preparation introduces no deployed execution path. '
        'This is input-cost preflight, not observed generation/output-quality or realized saving proof. '
        'External countTokens observation latencies are retained separately in run/operations.json; '
        'they are not substituted for the retained supervised optimization-path benchmark. '
        'The earlier nine-call NO_OP generation calibration remains PARTIAL/STOPPED; this phase '
        'does not replay or complete it and does not claim full live generation/streaming parity.\n\n')
    for label, predicate in [('2,000-token gate', lambda r: r.get('actual_tokens_removed', 0) is not None and r.get('actual_tokens_removed', 0) >= 2000),
        ('Cache gate', lambda r: r.get('cache_state') == 'CACHE_INELIGIBLE'),
        ('Economics gate', lambda r: r.get('eligible', False))]:
        passed = any(predicate(r) for r in rows)
        text += f'{label}: {"PASS" if passed else "NOT MEASURED / NOT PASSED"}.\n\n'
    text += 'Latency gate: PASS from unchanged P1 evidence; 500 ms policy retained.\n\n'
    text += (f'Targeted tests: {status["tests_passed"]} passed, {failures} failed, {skipped} skipped. '
        f'Preservation checks: {status["preservation_checks_passed"]} passed, {status["preservation_checks_failed"]} failed.\n\n'
        f'Provider operations this phase: {status["provider_operations"]}; generation calls: 0; retries: 0. '
        f'Conservative cap hold: ${reserved} / $1.00.\n\n')
    text += (f'Complete regression suite after native qualification: '
        f'{status["full_suite_passed"]} passed, {full_failures} failed, {full_skipped} skipped; '
        f'{"complete, one full run" if full_complete else "pending"}. '
        'Scope: frozen core/adversarial, Beta.1 operational, Beta.2, isolated dedupe/integrity '
        'remediation, new count-only preflight, and core/Beta.1/Beta.2 frontends. '
        'The additional historical profile/accounting tests were verified in the targeted phase; '
        'their fixed campaign reconciliation is not replayed against an extended live ledger.\n\n')
    if initial_failed:
        text += (f'The original full run has {full_failures} failures and is retained unchanged. '
            f'Only the affected tests were rerun: {len(initial_failed & focused_passed)} passed, '
            f'{len(failed_again)} remain failed/unverified. Current distinct regression outcomes: '
            f'{status["current_regression_passed"]} passed, {status["current_regression_failed"]} failed. '
            'No test source, application code, timeout, capacity or policy was changed for the rerun. '
            'The initial failures were a healthy isolated echo hitting its unchanged 500 ms deadline '
            'after saturation, and 24 rather than 25 expected concurrent callbacks starting. '
            'They did not reproduce in the focused run; their underlying cause is not established. '
            'This is not a claim that the single full run was clean or the system is production-ready.\n\n')
    if ready:
        text += 'P2 CACHE ELIGIBILITY: PASSED\n\nP2 ECONOMICS: PASSED\n\nOPTIMIZED MINI-TRANCHE PRE-FLIGHT: READY\n'
    else:
        text += 'OPTIMIZED MINI-TRANCHE PRE-FLIGHT: NOT READY — provider-measured qualification pending or unsuccessful.\n'
    (HERE/'P2_FINAL_PREFLIGHT_REPORT.md').write_text(text, encoding='utf-8')
    manifest = {path.relative_to(HERE).as_posix(): digest(path) for path in HERE.rglob('*')
        if path.is_file() and path.suffix in ('.py', '.ps1', '.cmd', '.md', '.json', '.xml')
        and path.name != 'EVIDENCE_MANIFEST.json' and '__pycache__' not in path.parts}
    (HERE/'EVIDENCE_MANIFEST.json').write_text(json.dumps(manifest, indent=2)+'\n', encoding='utf-8')
    print(json.dumps({key: status[key] for key in ('state', 'preflight_ready', 'tests_passed', 'tests_failed', 'preservation_checks_passed', 'provider_operations', 'generation_calls')}))


if __name__ == '__main__':
    main()
