"""Read-only evidence aggregation; no provider client, key or retry code."""
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
from statistics import median
import xml.etree.ElementTree as ET

HERE = Path(__file__).resolve().parent
OUT = HERE.parent


def total(rows, key):
    return sum((Decimal(row[key]) for row in rows), Decimal(0))


def main():
    from mini_run import verify_preservation
    checks = verify_preservation()
    state_path = HERE/'run/state.json'
    state = json.loads(state_path.read_text()) if state_path.exists() else dict(stage='HIDDEN_KEY_ENTRY_PENDING', pairs=[],
        admissions=[], stop_reason=None, generation_calls_attempted=0, generation_calls_completed=0,
        provider_operations=0, privacy_incidents=0, secret_incidents=0, tool_integrity_incidents=0)
    ops_path = HERE/'run/operations.json'
    ops = json.loads(ops_path.read_text()) if ops_path.exists() else []
    pairs = [row for row in state['pairs'] if row['completed']]
    optimized = [row for row in pairs if row['optimized']['strategy'] == 'DEDUPLICATE']
    money = [row['economics'] for row in optimized]
    input_before = sum(row['before_receipt']['tokens'] for row in pairs)
    input_after = sum(row['optimized']['transformed_provider_tokens'] for row in pairs)
    original_input_cost = Decimal(input_before)*Decimal('.75')/1000000
    gross = total(money, 'provider_gross_saving_usd')
    execution, penalty, net = (total(money, key) for key in ('execution_usd','latency_penalty_usd','modelled_net_usd'))
    policy_baseline = total(money, 'baseline_total_usd')
    latency = [row['optimized']['optimization_ms'] for row in optimized]
    budget_path = HERE/'run/budget.json'
    budget = json.loads(budget_path.read_text()) if budget_path.exists() else None
    test_path = HERE/'targeted-tests.xml'
    test_sources = (test_path, HERE/'final-boundary-tests.xml', HERE/'provider-id-tests.xml')
    tests = list({(case.attrib['classname'],case.attrib['name']):case for path in test_sources if path.exists()
        for case in ET.parse(path).getroot().iter('testcase')}.values())
    failures = sum(case.find('failure') is not None or case.find('error') is not None for case in tests)
    skipped = sum(case.find('skipped') is not None for case in tests)
    summary = dict(stage=state['stage'], success=state['stage']=='PASSED' and not failures and not skipped,
        exact_gate=state['stop_reason'] or ('NONE' if state['stage']=='PASSED' else
            next((row['optimized']['reason'] for row in pairs if row['optimized']['strategy']=='NO_OP'),
                 'INCOMPLETE_OR_PENDING')),
        generation_calls_attempted=state.get('generation_calls_attempted', sum(op['operation']=='BILLABLE_GENERATION' and op['attempted'] for op in ops)),
        generation_calls_completed=state.get('generation_calls_completed', sum(op['operation']=='BILLABLE_GENERATION' and op['completed'] for op in ops)), pairs_completed=len(pairs),
        optimized=len(optimized), noop=len(pairs)-len(optimized),
        blocked=sum(not row.get('eligible', False) for row in state['admissions']),
        provider_errors=sum(op.get('error', '').startswith('PROVIDER_') if op.get('error') else False for op in ops),
        original_provider_input_tokens=input_before, optimized_provider_input_tokens=input_after,
        tokens_removed=input_before-input_after,
        weighted_reduction_percent=str(Decimal(input_before-input_after)/input_before*100) if input_before else None,
        verified_provider_input_gross_saving_usd=str(gross),
        verified_provider_input_gross_saving_percent=str(gross/original_input_cost*100) if original_input_cost else None,
        siriusx_execution_usd=str(execution), configured_latency_penalty_usd=str(penalty),
        modelled_net_saving_usd=str(net),
        modelled_net_saving_percent=str(net/policy_baseline*100) if policy_baseline else None,
        optimization_p50_ms=median(latency) if latency else None,
        optimization_p95_ms=max(latency) if latency else None,
        optimization_max_ms=max(latency) if latency else None,
        quality_pass=sum(op.get('quality')=='PASS' for op in ops), quality_fail=sum(op.get('quality')=='FAIL' for op in ops),
        privacy_incidents=state['privacy_incidents'], tool_integrity_incidents=state['tool_integrity_incidents'],
        secret_incidents=state['secret_incidents'], provider_operations=state.get('provider_operations', len(ops)),
        cache_economics='UNVERIFIED', automatic_retries=0, rc1_changed=False, publicly_deployed=False,
        global_optimization_enabled=False, tests_passed=len(tests)-failures-skipped,
        tests_failed=failures, preservation_checks_passed=sum(checks.values()), budget=budget)
    summary['input_saving_verification'] = 'VERIFIED_NATIVE_MATCHED_PAIRS' if optimized else 'UNVERIFIED_NO_OPTIMIZED_MATCHED_PAIR'
    summary['failed_provider_statuses'] = [dict(pair=op['pair'], route=op['route'], http_status=op['http_status'])
        for op in ops if op.get('error')=='PROVIDER_HTTP_ERROR']
    (HERE/'summary.json').write_text(json.dumps(summary, indent=2)+'\n', encoding='utf-8')
    lines = ['# SiriusX Prism — first optimized private mini-tranche', '',
        f'State: **{state["stage"]}**. Exact gate: **{summary["exact_gate"]}**.', '',
        'Fixed private synthetic experiment only; frozen RC1 and operational Beta.2 are untouched. '
        'No public deployment, semantic compression, model routing, lossy pruning or larger tranche. '
        'Global controls remain disabled/shut down; the separately authorized single-use driver is capped '
        'at six native Gemini generations and six fresh count operations, with no retries.', '',
        'The existing planner/executor/evaluator/fallback and supervised one-shot OS processes run the optimization. '
        'Only fixed public synthetic case identifiers enter IPC, never a provider credential. '
        'READY admission never waits for worker startup. Fresh count/body/model receipts, cache exclusion, '
        '2,000-token floor, protected unit/prefix/tool/schema integrity, current privacy and repricing '
        'are enforced before provider dispatch, including the original 500 ms ceiling.', '',
        '[Cache documentation](https://ai.google.dev/gemini-api/docs/generate-content/caching), '
        'retrieved 2026-09-28: gemini-3.8-flash implicit minimum 4,096. This cohort also requires <=3,300, '
        'and no explicit/stateful cache reference. CACHE_INELIGIBLE is a specific cohort admission rule; '
        '**cache economics remain UNVERIFIED and no cache saving is claimed**.', '',
        'Verified input saving means the observed native input-token differential priced at the configured '
        '[paid text snapshot](https://ai.google.dev/gemini-api/docs/pricing): $0.75/M input, $3.75/M '
        'output/thought tokens. It is not invoice confirmation. Output variation receives no input-saving credit. '
        'Output costs are reported separately. Modeled net uses configured execution billing and '
        'actual optimization-path latency at $0.001/second; its percentage denominator is the unchanged '
        'policy baseline input plus equal 512-output/thought allowances. Gross percentage uses baseline INPUT cost.', '',
        'Fresh native count calls are nonbillable under the retained corrected accounting; they still consume '
        'shared admissions/attempts. Generation reservations remain fully held, including failures. '
        'The campaign maximum new reservation is $0.026370; the $1 lifetime cap is unchanged.', '',
        '| Aggregate | Value |', '|---|---:|']
    for key, value in summary.items():
        if key not in ('budget',): lines.append(f'| {key} | {value} |')
    lines += ['', 'P95 here is the nearest-rank maximum of at most three optimized samples, '
        'not a population latency claim. Optimization timing includes local admission, worker/IPC, '
        'reconstruction/integrity, repricing, serialization, durable reservation and final dispatch checks. '
        'Native count observations and provider inference are separate preflight/upstream measurements. '
        'Provider TTFT begins at upstream dispatch; request TTFT adds optimization latency.', '',
        'The preceding full regression remains 2,066 passed / 2 failed, with both affected tests passing '
        'unchanged focused reruns. This campaign does not erase those failures or claim production readiness. '
        'One representative mock benchmark measured 77.03 ms optimization and 5.54 ms transform; its '
        'timing gate passed, but Windows cleanup of its disposable mock SQLite directory raised a '
        'file-in-use error. The mock evidence and cleanup limitation are retained; the shared live ledger '
        'is never deleted. No second benchmark was run to conceal the warning.', '']
    for nominal, pair in ((65,'A'),(70,'B'),(75,'C')):
        row = next((row for row in state['pairs'] if row['pair']==pair), None)
        lines += [f'## Pair {pair}', '']
        if row is None:
            admission = next((item for item in state['admissions'] if item['pair']==pair), None)
            if admission:
                lines += [f'Nominal density {nominal}%; constructed density {admission["constructed_density"]}% context copies. '
                    f'Fresh ORIGINAL {admission["original_provider_tokens"]}, candidate TRANSFORMED '
                    f'{admission["transformed_provider_tokens"]}, expected removals {admission["actual_tokens_removed"]}. '
                    f'Cache state {admission["cache_state"]}. These are preflight counts, not completed generation usage.', '']
            lines += ['NOT COMPLETED. No matched-pair usage, live optimization timing or verified saving is available.', '']
        else:
            lines += [f'Nominal density {nominal}%; qualified construction {row["constructed_density"]}% context-unit copies. '
                'Pair A retains the approved density increase, not a new 65% qualifying claim.', '',
                '| Field | Value |', '|---|---:|',
                f'| Original native count | {row["before_receipt"]["tokens"]} |',
                f'| Candidate native count | {row["after_receipt"]["tokens"]} |']
        pair_ops = [op for op in ops if op['pair']==pair]
        if pair_ops:
            lines += ['| Operation | HTTP | Completed | Native count | Latency ms | Error |', '|---|---:|---|---:|---:|---|']
            for op in pair_ops:
                lines.append(f'| {op["route"]} | {op["http_status"]} | {op["completed"]} | {op.get("provider_tokens")} | {op["latency_ms"]} | {op.get("error")} |')
            lines.append('')
        if row is None:
            continue
        for route in ('direct','optimized'):
            observation = row[route]
            if observation is None: continue
            for key, value in observation.items():
                if key != 'economic_quote': lines.append(f'| {route}: {key} | {json.dumps(value, ensure_ascii=True) if isinstance(value,dict) else value} |')
        if row['economics']:
            for key, value in row['economics'].items(): lines.append(f'| economics: {key} | {value} |')
            opt, direct = row['optimized'], row['direct']
            lines += [f'| Provider TTFT delta ms | {opt["ttft_ms"]-direct["ttft_ms"]} |',
                f'| Request TTFT delta ms | {opt["ttft_ms"]+opt["optimization_ms"]-direct["ttft_ms"]} |',
                f'| Total request latency delta ms | {opt["latency_ms"]+opt["optimization_ms"]-direct["latency_ms"]} |']
        lines.append('')
    lines += ['## Budget', '', json.dumps(budget, indent=2) if budget else 'Retained ledger unchanged; live entry pending.', '']
    if not optimized:
        lines += ['No optimized generation was completed. Aggregate saving values of zero mean no demonstrated '
            'saving in this stopped run; economics and live optimized quality/latency remain UNVERIFIED. '
            'HTTP 503 returned no retained native generation usage. Its precise cause is unknown; '
            'the raw error body was not read or logged. The full generation reservation is retained '
            'because 503 is not treated as a verified nonbilling outcome. The failed live request ID '
            'was not retained: the observer previously captured safe IDs only for HTTP 200. That '
            'metadata ordering is corrected and mock-tested for future explicitly approved runs, '
            'without replaying this call. Do not invent the missing ID.', '']
    if summary['success']:
        lines += ['SIRIUSX PRISM', 'FIRST LIVE OPTIMIZATION: PASSED',
            f'VERIFIED LIVE PROVIDER SAVING: ${gross} ({summary["verified_provider_input_gross_saving_percent"]}%)',
            f'MODELLED LIVE NET SAVING: ${net} ({summary["modelled_net_saving_percent"]}%)']
    else:
        lines += ['FIRST LIVE OPTIMIZATION: BLOCKED', f'Gate: {summary["exact_gate"]}.']
    report = '\n'.join(lines)+'\n'
    (OUT/'OPTIMIZED_MINI_TRANCHE_REPORT.md').write_text(report, encoding='utf-8')
    (HERE/'OPTIMIZED_MINI_TRANCHE_REPORT.md').write_text(report, encoding='utf-8')
    if state_path.exists() and state['stage'] not in ('RUNNING',):
        beta_report = OUT/'PRIVATE_BETA_REPORT_0.1.0-beta.1.md'
        baseline = HERE/'BASELINE_PRIVATE_BETA_REPORT_0.1.0-beta.1.md'
        if not baseline.exists(): baseline.write_bytes(beta_report.read_bytes())
        marker = '# Retained previous beta report\n\n'
        original = baseline.read_text(encoding='utf-8')
        beta_report.write_text(report+'\n'+marker+original, encoding='utf-8')
    manifest = {path.relative_to(HERE).as_posix(): sha256(path.read_bytes()).hexdigest()
        for path in HERE.rglob('*') if path.is_file() and path.suffix in ('.py','.ps1','.cmd','.md','.json','.xml')
        and path.name != 'EVIDENCE_MANIFEST.json' and '__pycache__' not in path.parts
        and not any(part.startswith(('test-temp','offline-probe-')) for part in path.parts)}
    (HERE/'EVIDENCE_MANIFEST.json').write_text(json.dumps(manifest, indent=2)+'\n', encoding='utf-8')
    print(json.dumps({key:summary[key] for key in ('stage','generation_calls_attempted','generation_calls_completed','optimized','verified_provider_input_gross_saving_usd','modelled_net_saving_usd','tests_passed','tests_failed')}))


if __name__ == '__main__':
    main()
