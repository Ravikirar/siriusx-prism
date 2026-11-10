"""Metadata-only offline pre-flight report; never reads credentials or bodies."""
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import sqlite3
import xml.etree.ElementTree as ET

import cohort
import safe_cohort
import calibration
import prism_gemini38_profile as profile
from siriusx_beta2 import fixtures as f

HERE = Path(__file__).resolve().parent
OUT = HERE.parent


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    checks = {}
    rc1 = OUT/'releases/v0.1.0-rc.1'
    identity = json.loads((rc1/'RELEASE_IDENTITY.json').read_text())
    for label, parent in [('rc1_source', OUT/'siriusx'), ('rc1_release', rc1)]:
        for name, expected in identity['files_sha256'].items():
            checks[f'{label}:{name}'] = digest(parent/name) == expected
    revision = OUT/'releases/v0.1.0-beta.2/revision-2'
    beta = json.loads((revision/'RELEASE_IDENTITY.json').read_text())
    for name, expected in beta['source_files_sha256'].items():
        checks[f'operational_beta2:{name}'] = digest(OUT/'siriusx-beta2'/name) == expected
    p1 = json.loads((OUT/'siriusx-beta2-integrity-remediation/EVIDENCE_MANIFEST.json').read_text())
    checks['p1_report_unchanged'] = digest(OUT/'PRIVATE_BETA_REMEDIATION_REPORT.md') == p1['report_sha256']
    pin = json.loads((OUT/'siriusx-beta2/PARENT_LEDGER_PIN.json').read_text())
    checks['historical_ledger_unchanged'] = digest(OUT/'STAGING_BUDGET_LEDGER.json') == pin['sha256']
    flags = json.loads((OUT/'siriusx-beta/run/controls.json').read_text())
    checks['live_beta_controls_unchanged'] = flags == dict(optimization_enabled=False,
        live_approved=False, shutdown=True, privacy_allowed=True, route_allowed=True)
    with sqlite3.connect((OUT/'siriusx-beta/run/spend.sqlite3').resolve().as_uri()+'?mode=ro', uri=True) as db:
        rows = db.execute('SELECT amount FROM dispatch').fetchall()
        inherited = db.execute('SELECT amount FROM baseline').fetchone()[0]
    total = sum((Decimal(r[0]) for r in rows), Decimal(inherited))
    checks['shared_spend_cap_retained'] = total <= 1 and inherited == '0.20914973'
    suites = [ET.parse(HERE/name).getroot().findall('testsuite')
              for name in ('targeted-tests.xml', 'profile-tests.xml')]
    # Pytest changes class/module prefixes when the invocation root changes.
    # Normalize by test-module basename; preserve each parameterized case name.
    test_cases = {case.attrib['classname'].split('.')[-1]+'.'+case.attrib['name']: case
                  for batch in suites for suite in batch for case in suite.findall('testcase')}
    failures = sum(case.find('failure') is not None or case.find('error') is not None for case in test_cases.values())
    skipped = sum(case.find('skipped') is not None for case in test_cases.values())
    checks['targeted_tests_all_passed'] = failures == skipped == 0 and len(test_cases) >= 240
    state_path = HERE/'run/state.json'
    state = json.loads(state_path.read_text()) if state_path.exists() else dict(
        stage='KEY_ENTRY_PENDING', records=[], direct_repeatability='UNVERIFIED',
        noop_parity='UNVERIFIED', streaming='UNVERIFIED', stop_reason=None)
    cases = []
    for ratio in (20, 30, 40):
        original = safe_cohort.request(ratio)
        before, after = cohort.estimated_tokens(original), cohort.estimated_tokens(f.distinct(original))
        ctx = cohort.context(original, before, after)
        _, evaluated = cohort.integrity(original, ctx)
        native = cohort.native(original)
        receipt = calibration.receipt(native, before, 'TEST_DATA')
        quote = profile.preflight(native, receipt, after, 100)
        cases.append(dict(duplicate_density_percent=ratio, provider_counted_original_tokens=None,
            provider_counted_forwarded_tokens=None, heuristic_original_tokens=before,
            heuristic_forwarded_tokens=after, token_basis='HEURISTIC_TEST_DATA_NOT_GEMINI_COUNT',
            conditional_cache_state=profile.classify(native, receipt).cache_state.value,
            actual_cache_state='UNVERIFIED_UNTIL_NATIVE_COUNT', quality=evaluated.status.value,
            frozen_planner_strategy=ctx.decision.selected_strategy.value,
            nominal_input_saving_usd=str(Decimal(before-after)*Decimal('.75')/1000000),
            **quote))
    # Independent of tokenizer estimates: even 40% of any <4096-token original
    # cannot satisfy the 2000-token floor or cover retained count reservations.
    maximum_removed = 4095*40//100
    checks['unchanged_duplicate_floor_blocks_all_requested_densities'] = maximum_removed < 2000
    checks['even_optimistic_input_saving_cannot_cover_count_reservations'] = (
        Decimal(maximum_removed)*Decimal('.75')/1000000 < Decimal('.002'))
    result = dict(model=profile.MODEL, service=profile.SERVICE, documentation_url=profile.DOCUMENTATION_URL,
        documentation_retrieved=profile.RETRIEVED_DATE, official_cache_minimum_tokens=4096,
        calibration_stage=state['stage'], live_completed_generations=len(state['records']),
        direct_repeatability=state['direct_repeatability'], noop_parity=state['noop_parity'],
        streaming=state['streaming'], stop_reason=state['stop_reason'], cases=cases,
        targeted_tests=dict(passed=len(test_cases)-failures-skipped, failed=failures, skipped=skipped),
        preservation_checks_passed=sum(checks.values()), preservation_checks_failed=sum(not v for v in checks.values()),
        checks=checks, lifetime_reserved_usd=str(total), provider_operations_lifetime=145+len(rows),
        optimization_enabled=False, rc1_changed=False, optimized_mini_tranche='BLOCKED_BY_ECONOMICS')
    (HERE/'status.json').write_text(json.dumps(result, indent=2), encoding='utf-8')
    assert not result['preservation_checks_failed']
    lines = [
        '# SiriusX Prism Beta.2 — Gemini 3.8 Flash profile pre-flight', '',
        '**OPTIMIZED MINI-TRANCHE PRE-FLIGHT: NOT READY — BLOCKED BY ECONOMICS**', '',
        f'Model: `{profile.MODEL}`. Service: native Gemini Developer Generate Content API. '
        f'Official implicit-cache minimum: **4,096 input tokens**. Documentation retrieved {profile.RETRIEVED_DATE}.', '',
        f'[Official caching documentation]({profile.DOCUMENTATION_URL}), updated 2026-09-11 UTC: '
        'the minimum table explicitly lists Gemini 3.8 Flash at 4,096. '
        f'[Exact model reference](https://ai.google.dev/gemini-api/docs/models/gemini-3.8-flash), updated 2026-09-02 UTC: '
        'stable model, caching/tools/structured-output support; use low thinking because minimal is unsupported.', '',
        f'[Pricing source]({profile.PRICING_URL}), retrieved {profile.RETRIEVED_DATE}. '
        'This separate profile uses the configurable paid standard text snapshot applicable through December 2026: '
        '$0.75 input, $0.075 cached input and $3.75 output/thought tokens per million. '
        'These are assumptions for the profile, not RC1 defaults, a bill, or proof of the key’s billing tier.', '',
        '## Cache enforcement', '',
        'Only an exact native countTokens receipt bound to the ORIGINAL synthetic outbound body and exact model '
        'can prove ineligibility. Below 4,096, with explicit/stateful mechanisms excluded: '
        '`CACHE_INELIGIBLE / BELOW_DOCUMENTED_CACHE_MINIMUM`. At/above 4,096, missing/estimated counts, '
        'mismatched model/body, or explicit/stateful references: UNKNOWN => NO_OP. '
        'The old model classification and all frozen sources remain unchanged. No nonce or omitted cached-usage field is evidence of a miss.', '',
        '## Minimal live calibration', '',
        f'Current stage: **{state["stage"]}**. Direct token repeatability: **{state["direct_repeatability"]}**. '
        f'DIRECT/SiriusX NO_OP parity: **{state["noop_parity"]}**. Streaming sanity: **{state["streaming"]}**. '
        f'Completed generations: {len(state["records"])}. Stop reason: {state["stop_reason"] or "none"}.', '',
        'The hidden-key launcher permits exactly three identical DIRECT nonstream generations, then three '
        'alternating DIRECT/SiriusX NO_OP streaming pairs. Each has a native countTokens preflight: '
        'maximum nine generations and eighteen provider operations. The SiriusX route invokes the real frozen '
        'gateway pipeline, validates byte/model parity, and uses the same fixed native adapter. '
        'This is pipeline/adapter calibration; no new network-listening gateway is deployed. '
        'Both routes retain native usage, validate structured output/Unicode and require matching counts/model IDs. '
        'The observer uses the previously reviewed incremental SSE parser. No retries, cache creation, semantic '
        'compression, model routing or optimized live generation exists in this launcher.', '',
        '## Synthetic cohort — offline estimates only', '',
        'The unchanged 35-unit calibration fixture measured **3,984 native input tokens**, '
        'rather than its 3,406 heuristic estimate. That is below the cache threshold but outside the requested '
        '3,000–3,500 safe margin and is excluded from the optimization cohort. Its source/body evidence is preserved. '
        'A separate, unexecuted 28-unit draft retains protected numbers, dates, negations, constraints, Unicode, '
        'source IDs, tool history and schema. Duplicate unit fractions are 17.86%, 28.57% and 39.29%; '
        'the duplicate fraction of the full request is lower because shared instructions/schema remain. '
        'No provider counts were invented. The smaller draft estimates below must be confirmed by native countTokens '
        'before any future request; it is not a cache receipt or live eligibility proof.', '',
        '| Case | Original estimate | Forwarded estimate | Native counts | Conditional cache | Quality | Gross lower bound $ | Modelled net lower bound $ | Decision |',
        '|---|---:|---:|---|---|---|---:|---:|---|',
    ]
    for row in cases:
        lines.append(f'| {row["duplicate_density_percent"]}% | {row["heuristic_original_tokens"]} | '
            f'{row["heuristic_forwarded_tokens"]} | Pending | CACHE_INELIGIBLE only if native count confirms | '
            f'{row["quality"]} | {row["provider_gross_lower_usd"]} | {row["modelled_net_lower_usd"]} | NO_OP |')
    lines += ['', 'All three projected representations pass the existing full integrity checks, but both the frozen '
        'planner and retained Beta.2 eligibility formula reject them. The formula includes execution, both $0.001 '
        'count reservations, 100 ms latency valuation and the full 512-token output bound without credit for avoided '
        'counterfactual output. The 100 ms value is an offline scenario, not a measured new cohort P95.', '',
        '**The blocker cannot be fixed by calibration alone.** At 3,500 original tokens, 40% duplicates remove at '
        'most 1,400 tokens; even at 4,095 they remove at most 1,638. The unchanged minimum is 2,000. '
        'Moreover the optimistic input-only saving at 3,500/40% is $0.00105, below the retained $0.002 count '
        'reservations before execution, output and latency. No economic or safety threshold was lowered.', '',
        'P1 latency remains independently verified: medium P95 220.7 ms, large 308.5 ms, very-large 376.3 ms. '
        'No latency remediation/benchmark was reopened. Optimization capacity was not activated for this ineligible cohort.', '',
        '## Tests and retained state', '',
        f'Targeted distinct tests: **{len(test_cases)-failures-skipped} passed, {failures} failed, {skipped} skipped**. '
        'The 238-test focused run is merged with final profile/draft tests by test-module name and parameterized '
        'case name, removing duplicate invocations. Profile tests cover shared campaign caps; draft tests '
        'cover exact unit counts, full integrity and economic exclusion. No full regression suite ran. '
        'Evidence: `targeted-tests.xml`, `profile-tests.xml`, `status.json`.', '',
        f'Frozen/source/policy/ledger preservation checks: **{sum(checks.values())} passed, '
        f'{sum(not v for v in checks.values())} failed**. RC1 changed: **NO**. Operational Beta.2/P1 report unchanged. '
        'Live beta optimization and approval stay OFF; shutdown stays ON. External/custom callback isolation is unchanged.', '',
        f'Current shared lifetime reservation: **${total}**, within $1. Nine NO_OP count/generation pairs reserve '
        'at most **$0.05392125**. The existing shared ledger enforces unchanged $0.02/request, $0.10/hour, '
        '$0.25/day, $1/lifetime and daily-admission caps; a conservative campaign check precedes key entry. '
        'Reservations are retained, with no inferred count-endpoint price, free-tier discount or refund.', '',
        'The current live run STOPPED on a provider HTTP error while attempting generation 7 (SiriusX streaming). '
        'Three initial DIRECT requests reported exactly 3,984 prompt tokens each, matching native counts. '
        'One complete DIRECT/SiriusX streaming pair passed body/model/input-accounting/quality checks; '
        'the next DIRECT streaming request also passed. Overall nine-call parity and streaming calibration '
        'remain UNVERIFIED. The original observer did not retain the failing HTTP status; it is unknown, '
        'not inferred as a rate limit. Seven count attempts and seven generation attempts were reserved: '
        'six generations succeeded and the seventh failed. No automatic retry or further live call was made.', '',
        'No optimized mini-tranche is ready or approved, even if a later manual NO_OP calibration succeeds. '
        'No deployment, expanded budget, new provider, policy weakening or additional investigation of the old model.', '',
        '**P2 cache rule: verified offline. Optimized pre-flight: BLOCKED BY ECONOMICS.**',
    ]
    (HERE/'P2_GEMINI38_REPORT.md').write_text('\n'.join(lines)+'\n', encoding='utf-8')
    manifest = {path.name: digest(path) for path in HERE.iterdir() if path.is_file()
                and path.name != 'EVIDENCE_MANIFEST.json'}
    (HERE/'EVIDENCE_MANIFEST.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')
    print(json.dumps({k: result[k] for k in ('calibration_stage', 'live_completed_generations', 'targeted_tests',
                                           'preservation_checks_passed', 'preservation_checks_failed', 'lifetime_reserved_usd')}))


if __name__ == '__main__':
    main()
