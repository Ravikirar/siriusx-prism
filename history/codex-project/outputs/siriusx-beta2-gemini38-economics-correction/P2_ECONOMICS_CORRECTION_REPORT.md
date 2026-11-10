# P2 economics correction — offline, pre-flight remains blocked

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
| Original input tokens (heuristic) | 2730 | 2730 | 2730 |
| Forwarded tokens (heuristic) | 2307 | 2054 | 1800 |
| Tokens removed (heuristic) | 423 | 676 | 930 |
| Baseline input cost $ | 0.00204750 | 0.00204750 | 0.00204750 |
| Optimized input cost $ | 0.00173025 | 0.00154050 | 0.00135000 |
| Output reservation EACH path $ | 0.00192 | 0.00192 | 0.00192 |
| Incremental output reservation $ | 0 | 0 | 0 |
| countTokens reservation $ | 0 | 0 | 0 |
| Execution cost $ | 0.0000033 | 0.0000033 | 0.0000033 |
| Latency penalty $ | 0.0001 | 0.0001 | 0.0001 |
| Other fixed reservation $ | 0 | 0 | 0 |
| Provider gross saving $ | 0.00031725 | 0.00050700 | 0.00069750 |
| Modeled net saving $ | 0.00021395 | 0.00040370 | 0.00059420 |
| Old erroneous modeled net $ | -0.00370605 | -0.0035163 | -0.0033258 |
| Money thresholds pass | False | True | True |
| Core monetary planner strategy | NO_OP | DEDUPLICATE | DEDUPLICATE |
| Beta eligible | False | False | False |
| Blocking reason | TOO_FEW_DUPLICATES | TOO_FEW_DUPLICATES | TOO_FEW_DUPLICATES |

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

Targeted tests: 288 passed, 0 failed, 0 skipped. Preservation checks: 249 passed, 0 failed.
No full regression suite or unrelated latency benchmark was rerun. RC1 changed: NO.
