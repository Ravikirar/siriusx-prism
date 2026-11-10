"""Metadata-only offline report and preservation verification."""
from hashlib import sha256
import json
from pathlib import Path
import xml.etree.ElementTree as ET

import audit
import cohort
import corrected_cohort as c
import economics_correction as e
import native_protocol as p
import prism_gemini38_profile as profile
from siriusx_beta2 import fixtures as f
from siriusx_beta2.economics import quote_uncached

HERE = Path(__file__).resolve().parent
OUT = HERE.parent


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2, allow_nan=False)+'\n', encoding='utf-8')


def main():
    checks = {}
    rc1 = OUT/'releases/v0.1.0-rc.1'
    identity = audit.load(rc1/'RELEASE_IDENTITY.json')
    for label, folder in (('rc1_source', OUT/'siriusx'), ('rc1_release', rc1)):
        for name, expected in identity['files_sha256'].items():
            checks[f'{label}:{name}'] = audit.digest(folder/name) == expected
    beta = audit.load(OUT/'releases/v0.1.0-beta.2/revision-2/RELEASE_IDENTITY.json')
    for name, expected in beta['source_files_sha256'].items():
        checks[f'operational_beta2:{name}'] = audit.digest(OUT/'siriusx-beta2'/name) == expected
    old_profile = OUT/'siriusx-beta2-gemini38-profile'
    for name, expected in audit.load(old_profile/'EVIDENCE_MANIFEST.json').items():
        checks[f'previous_profile:{name}'] = audit.digest(old_profile/name) == expected
    p1 = audit.load(OUT/'siriusx-beta2-integrity-remediation/EVIDENCE_MANIFEST.json')
    checks['p1_report_unchanged'] = audit.digest(OUT/'PRIVATE_BETA_REMEDIATION_REPORT.md') == p1['report_sha256']
    pin = audit.load(OUT/'siriusx-beta2/PARENT_LEDGER_PIN.json')
    checks['historical_ledger_unchanged'] = audit.digest(OUT/'STAGING_BUDGET_LEDGER.json') == pin['sha256']
    checks['live_beta_controls_disabled'] = audit.load(OUT/'siriusx-beta/run/controls.json') == dict(
        optimization_enabled=False, live_approved=False, shutdown=True, privacy_allowed=True, route_allowed=True)
    reconciliation = audit.save_reconciliation()
    by_case = {case.attrib['classname'].split('.')[-1]+'.'+case.attrib['name']: case
               for name in ('targeted-tests.xml', 'core-targeted-tests.xml', 'planner-consistency-tests.xml')
               for case in ET.parse(HERE/name).getroot().iter('testcase')}
    tests = list(by_case.values())
    failed = sum(case.find('failure') is not None or case.find('error') is not None for case in tests)
    skipped = sum(case.find('skipped') is not None for case in tests)
    checks['targeted_tests_passed'] = failed == skipped == 0
    cases = []
    for ratio in (20, 30, 40):
        original = c.request(ratio)
        optimized = f.distinct(original)
        before, after = cohort.estimated_tokens(original), cohort.estimated_tokens(optimized)
        native = cohort.native(original)
        receipt = dict(model=profile.MODEL, tokens=before, body_sha256=sha256(p.encode(native)).hexdigest(), source='TEST_DATA')
        applicability = e.classify(native, receipt)
        evaluation = f.integrity(original, optimized, c.context(original, before, after))
        new = e.quote(before, after, 100, applicability)
        old = quote_uncached(profile.LIMITS, before, after, 100, applicability).metadata()
        cases.append(dict(duplicate_context_target_percent=ratio, context_units=len(original['retrieved_documents']),
            duplicate_context_units=len(original['retrieved_documents'])-len(optimized['retrieved_documents']),
            original_gemini_count=None, forwarded_gemini_count=None,
            token_basis='HEURISTIC_TEST_DATA_ONLY_NOT_NATIVE_COUNT', live_cache_state='UNKNOWN',
            integrity=evaluation.status.value, core_monetary_strategy=c.context(original, before, after).decision.selected_strategy.value,
            old_formula_net_usd=old['modelled_net_lower_usd'], **new))
    checks['all_cases_integrity_passed'] = all(row['integrity'] == 'PASS' for row in cases)
    checks['duplicate_floor_unchanged'] = e.LIMITS.minimum_duplicate_tokens == 2000
    checks['monetary_floors_unchanged'] = all(getattr(profile.LIMITS, name) == getattr(e.LIMITS, name)
        for name in ('minimum_duplicate_ratio', 'minimum_provider_gross_saving_usd',
        'minimum_provider_gross_saving_percent', 'minimum_modelled_net_saving_usd', 'minimum_modelled_net_saving_percent'))
    checks['no_eligible_case'] = all(not row['accepted'] for row in cases)
    checks['cap_not_reduced_by_reconciliation'] = reconciliation['before_reserved_usd'] == reconciliation['conservative_cap_hold_usd']
    checks['latency_limit_unchanged'] = e.LIMITS.maximum_added_latency_ms == 500
    if not all(checks.values()):
        raise ValueError('CORRECTION_PRESERVATION_CHECK_FAILED')
    status = dict(model=profile.MODEL, date='2026-09-28', count_tokens_billing='NON_BILLABLE_TOKEN_COUNT',
        spend_ledger_bug_found=True, asymmetric_output_reservation_bug_found=True,
        core_planner_changed=False, rc1_changed=False, deployed=False, live_calls=0,
        old_fixture_native_tokens=3984, new_fixture_native_tokens=None,
        native_target_minimum=3100, native_target_maximum=3300, cache_threshold=4096,
        target_minimum_safety_margin_tokens=796, actual_safety_margin_tokens=None,
        cache_eligibility='RULE_VERIFIED_COHORT_UNMEASURED', economics='BLOCKED_BY_RETAINED_DUPLICATE_SIZE_GATE',
        optimized_mini_tranche='NOT_READY', count_reconciliation=reconciliation['corrected_provider_reserved_view_usd'],
        conservative_cap_hold=reconciliation['conservative_cap_hold_usd'], cases=cases,
        tests_passed=len(tests)-failed-skipped, tests_failed=failed, tests_skipped=skipped,
        preservation_checks_passed=sum(checks.values()), preservation_checks_failed=0)
    write_json(HERE/'status.json', status)
    write_json(HERE/'preservation-checks.json', checks)
    text = '''# P2 economics correction — offline, pre-flight remains blocked

Gemini countTokens billing status: NON_BILLABLE_TOKEN_COUNT.
Spend-ledger bug found: YES. Asymmetric output/double-counting bug found: YES.
Core planner changed: NO. RC1 changed: NO. Deployment: NO. Live calls: 0.

The correction is a separate staging/beta profile overlay. The executed previous
profile, stopped journal, operational Beta.2 build, RC1 and P1 evidence stay intact.
This report supersedes the previous inference that retained count reservations
make all small cohorts uneconomic. There is still an independent eligibility blocker.

## Official billing and exact operation

Retrieved 2026-09-28: [Gemini Developer billing](https://ai.google.dev/gemini-api/docs/billing)
names the token-count operation GetTokens and says it is nonbilled and outside
inference quota. [Native REST reference](https://ai.google.dev/api/tokens)
names the matching token-only method models.countTokens, whose endpoint is
POST https://generativelanguage.googleapis.com/v1beta/models/{model}:countTokens.
The naming correspondence is our interpretation of these same-service docs;
we do not import a Vertex/Enterprise billing rule. Retained staging source uses
this exact Developer endpoint with generateContentRequest. The correction applies
only to closed native endpoints, not arbitrary services or callbacks.

generateContent and streamGenerateContent are BILLABLE_GENERATION. OTHER operations
are refused by this profile rather than assumed free. Counting still consumes a
local provider attempt and request admission; noninference quota does not imply
unlimited requests. Per-request/hour/day/total caps and daily admissions stay unchanged.

The same billing FAQ exempts failed HTTP 400/500 generations. Future failure-cost
calculation follows that rule. Unknown status, timeout, 200 followed by validation
failure, and other status codes retain the full generation hold. The prior stopped
HTTP error's status was discarded, so its full $0.00499125 reservation remains;
its cause/transience remains UNRESOLVED. No error was retried or newly reclassified.

## Reservation reconciliation

`BILLING_RECONCILIATION.json` classifies all 119 retained Gemini operations:
70 NON_BILLABLE_TOKEN_COUNT, 49 BILLABLE_GENERATION, 0 OTHER. It binds individual
orders/UUIDs/ledger rows to observer metadata and source hashes. The stopped last
pair uses the recorded budget delta plus source control flow; reserving generation
was reachable only after successful token counting. Amount equality alone is not proof.

| Campaign | Count calls | Incorrect count holds | Generation holds kept |
|---|---:|---:|---:|
| Original Gemini calibration | 11 | $0.011 | $0.00725450 |
| Original Gemini dedupe experiment | 18 | $0.018 | $0.13454000 |
| Private beta tranche 1 | 34 | $0.034 | $0.06253950 |
| Gemini 3.8 NO_OP calibration | 7 | $0.007 | $0.03493875 |

Before: $0.34762798. Proven nonbillable adjustment: $0.070.
Corrected provider-reserved accounting view: $0.27762798 (including unchanged
Inception $0.03835523). This is not an invoice reconciliation or real refund.
Historical entries are not deleted/re-written. Spending admission conservatively
continues holding $0.34762798 against $1; credits do not expand available budget.

The corrected NativeSpendLedger records future native counts at $0 and generation
calls at full uncached input bound plus 512 output/thought tokens. It shares the
existing admission/dispatch ledger and additionally records each native operation
class in the same transaction. It is tested offline; no live runner is activated.
Example at a declared 3,300-token bound: old count+generation reservation $0.005395;
new $0.004395. Two counts plus two generations: $0.010790 -> $0.008790.
Bounds must be established by the exact native preflight before dispatch.

## Marginal economics and synthetic fixtures

[Current paid Standard Gemini 3.8 rates](https://ai.google.dev/gemini-api/docs/pricing),
retrieved 2026-09-28: input $0.75/M; output including thoughts $3.75/M;
cached input $0.075/M through 2026-12-31. These are configured snapshots, not
authoritative library defaults or actual account invoices. No grounding/storage
or semantic compressor is enabled.

Both counterfactuals reserve the same 512 output/thought budget ($0.00192 each).
Subtracting the two full provider totals cancels that unchanged bound; no output
saving is claimed. The old quote charged the entire output bound only against the
optimized lower comparison, then added two count holds ($0.002). The correction
increases modeled net by exactly $0.00392. Legitimate execution/request fee and
latency penalty remain: at the configured 100 ms estimate, $0.0000033 execution
and $0.0001 latency. Actual latency remains unmeasured for this cohort; prior P1
P95 evidence 220.7/308.5/376.3 ms is retained, and the 500 ms hard limit is unchanged.

Old fixture: exact native 3,984 tokens, margin 112 tokens — excluded.
New fixture: 27 units, target native ORIGINAL 3,100–3,300; actual native count NOT
MEASURED. Heuristic original estimate is 2,730 and is NOT a Gemini count. The draft
is smaller without changing protected task/answer, tools, schema, numbers, dates,
negations, Unicode or unique source units during dedupe. The three constructed
duplicate-context ratios are 5/27=18.52%, 8/27=29.63%, 11/27=40.74%; common instructions
make total-input duplicate fractions smaller. No fixed tokenizer offset is inferred.

[Official Generate Content cache minimum](https://ai.google.dev/gemini-api/docs/generate-content/caching)
is 4,096 (retrieved 2026-09-28). Qualification requires an exact original native
count <=3,300 AND <4,096 AND no explicit/stateful cache reference, bound to this
model and exact public synthetic body. Target margin >=796 tokens (19.43% below
threshold), actual margin UNMEASURED. Missing/invalid/count>3300/explicit-reference
evidence stays UNKNOWN => NO_OP. Offline TEST DATA cannot authorize a live request.

All amounts below are **HEURISTIC OFFLINE PROJECTIONS**, not native measured savings.

| Term | ~20% context | ~30% context | ~40% context |
|---|---:|---:|---:|
'''
    fields = [('Original input tokens (heuristic)', 'original_tokens'), ('Forwarded tokens (heuristic)', 'forwarded_tokens'),
        ('Tokens removed (heuristic)', 'removed_tokens'), ('Baseline input cost $', 'baseline_input_usd'),
        ('Optimized input cost $', 'optimized_input_usd'), ('Output reservation EACH path $', 'baseline_output_reservation_usd'),
        ('Incremental output reservation $', 'incremental_output_reservation_usd'),
        ('countTokens reservation $', 'count_tokens_reservation_usd'), ('Execution cost $', 'execution_usd'),
        ('Latency penalty $', 'latency_penalty_usd'), ('Other fixed reservation $', 'other_fixed_reservation_usd'),
        ('Provider gross saving $', 'provider_gross_saving_usd'), ('Modeled net saving $', 'modelled_net_usd'),
        ('Old erroneous modeled net $', 'old_formula_net_usd'), ('Money thresholds pass', 'monetary_thresholds_passed'),
        ('Core monetary planner strategy', 'core_monetary_strategy'),
        ('Beta eligible', 'accepted'), ('Blocking reason', 'reason')]
    for label, key in fields:
        text += '| '+label+' | '+' | '.join(str(row[key]) for row in cases)+' |\n'
    text += '''
## Remaining gate and exact break-even

At 100 ms: net = removed_tokens * $0.75 / 1,000,000 - $0.0000033 - $0.0001.
Positive monetary net needs >137.733333 tokens, hence >=138 integer tokens.
The $0.00025 minimum net requires >=472 removed tokens; $0.0005 minimum gross
requires >=667. Percent floors use baseline input PLUS the equal output budget,
as in the unchanged core planner. For these sizes the absolute dollar floors bind.
At the 500 ms ceiling, execution is $0.0000149, latency penalty $0.0005;
the minimum net dollar floor needs >=1,020 removed tokens. None of these costs
or thresholds were reduced to force a pass.

The retained additional duplicate-size floor is **2,000 removed tokens**.
30%/40% drafts pass modeled money floors at 100 ms, but every case is rejected by
TOO_FEW_DUPLICATES. At <=3,300 original tokens, even 40.74% of the ENTIRE request
is <=1,345 duplicates; context-only duplication yields fewer. Supporting 2,000
removed tokens below this size would need at least 60.61% total-input duplication,
outside the requested cohort. Increasing tokens to meet the size gate at 40%
would need >=5,000 originals and would lose this cache-ineligible proof.

Thus the corrected economics are not uniformly negative. Money savings and
strategy eligibility must be reported separately. No threshold was lowered.
No live confirmation is prepared/run because no requested case is eligible;
exact new native token counts and full NO_OP calibration remain pending.
The previous provider HTTP error cannot yet be called transient. Optimized live
requests remain disabled. No blanket READY/PASSED statement is justified.

P2 CACHE RULE: VERIFIED
P2 CACHE COHORT: UNMEASURED
P2 ECONOMICS: BLOCKED BY RETAINED DUPLICATE-SIZE GATE
OPTIMIZED MINI-TRANCHE PRE-FLIGHT: NOT READY

'''
    text += (f'Targeted tests: {status["tests_passed"]} passed, {failed} failed, {skipped} skipped. '
             f'Preservation checks: {status["preservation_checks_passed"]} passed, 0 failed.\n'
             'No full regression suite or unrelated latency benchmark was rerun. RC1 changed: NO.\n')
    (HERE/'P2_ECONOMICS_CORRECTION_REPORT.md').write_text(text, encoding='utf-8')
    files = {path.relative_to(HERE).as_posix(): audit.digest(path)
             for path in HERE.rglob('*') if path.is_file() and (path.suffix in ('.py', '.md', '.json', '.xml'))
             and '__pycache__' not in path.parts and path.name != 'EVIDENCE_MANIFEST.json'}
    write_json(HERE/'EVIDENCE_MANIFEST.json', files)
    print(json.dumps({k: status[k] for k in ('tests_passed', 'tests_failed', 'preservation_checks_passed',
        'rc1_changed', 'live_calls', 'economics', 'optimized_mini_tranche')}))


if __name__ == '__main__':
    main()
