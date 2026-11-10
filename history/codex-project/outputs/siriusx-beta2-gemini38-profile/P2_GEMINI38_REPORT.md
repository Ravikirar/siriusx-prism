# SiriusX Prism Beta.2 — Gemini 3.8 Flash profile pre-flight

**OPTIMIZED MINI-TRANCHE PRE-FLIGHT: NOT READY — BLOCKED BY ECONOMICS**

Model: `gemini-3.8-flash`. Service: native Gemini Developer Generate Content API. Official implicit-cache minimum: **4,096 input tokens**. Documentation retrieved 2026-09-27.

[Official caching documentation](https://ai.google.dev/gemini-api/docs/generate-content/caching), updated 2026-09-11 UTC: the minimum table explicitly lists Gemini 3.8 Flash at 4,096. [Exact model reference](https://ai.google.dev/gemini-api/docs/models/gemini-3.8-flash), updated 2026-09-02 UTC: stable model, caching/tools/structured-output support; use low thinking because minimal is unsupported.

[Pricing source](https://ai.google.dev/gemini-api/docs/pricing), retrieved 2026-09-27. This separate profile uses the configurable paid standard text snapshot applicable through December 2026: $0.75 input, $0.075 cached input and $3.75 output/thought tokens per million. These are assumptions for the profile, not RC1 defaults, a bill, or proof of the key’s billing tier.

## Cache enforcement

Only an exact native countTokens receipt bound to the ORIGINAL synthetic outbound body and exact model can prove ineligibility. Below 4,096, with explicit/stateful mechanisms excluded: `CACHE_INELIGIBLE / BELOW_DOCUMENTED_CACHE_MINIMUM`. At/above 4,096, missing/estimated counts, mismatched model/body, or explicit/stateful references: UNKNOWN => NO_OP. The old model classification and all frozen sources remain unchanged. No nonce or omitted cached-usage field is evidence of a miss.

## Minimal live calibration

Current stage: **STOPPED**. Direct token repeatability: **PASS**. DIRECT/SiriusX NO_OP parity: **UNVERIFIED**. Streaming sanity: **UNVERIFIED**. Completed generations: 6. Stop reason: PROVIDER_HTTP_ERROR.

The hidden-key launcher permits exactly three identical DIRECT nonstream generations, then three alternating DIRECT/SiriusX NO_OP streaming pairs. Each has a native countTokens preflight: maximum nine generations and eighteen provider operations. The SiriusX route invokes the real frozen gateway pipeline, validates byte/model parity, and uses the same fixed native adapter. This is pipeline/adapter calibration; no new network-listening gateway is deployed. Both routes retain native usage, validate structured output/Unicode and require matching counts/model IDs. The observer uses the previously reviewed incremental SSE parser. No retries, cache creation, semantic compression, model routing or optimized live generation exists in this launcher.

## Synthetic cohort — offline estimates only

The unchanged 35-unit calibration fixture measured **3,984 native input tokens**, rather than its 3,406 heuristic estimate. That is below the cache threshold but outside the requested 3,000–3,500 safe margin and is excluded from the optimization cohort. Its source/body evidence is preserved. A separate, unexecuted 28-unit draft retains protected numbers, dates, negations, constraints, Unicode, source IDs, tool history and schema. Duplicate unit fractions are 17.86%, 28.57% and 39.29%; the duplicate fraction of the full request is lower because shared instructions/schema remain. No provider counts were invented. The smaller draft estimates below must be confirmed by native countTokens before any future request; it is not a cache receipt or live eligibility proof.

| Case | Original estimate | Forwarded estimate | Native counts | Conditional cache | Quality | Gross lower bound $ | Modelled net lower bound $ | Decision |
|---|---:|---:|---|---|---|---:|---:|---|
| 20% | 2814 | 2392 | Pending | CACHE_INELIGIBLE only if native count confirms | PASS | -0.0016035 | -0.0037068 | NO_OP |
| 30% | 2814 | 2138 | Pending | CACHE_INELIGIBLE only if native count confirms | PASS | -0.0014130 | -0.0035163 | NO_OP |
| 40% | 2814 | 1885 | Pending | CACHE_INELIGIBLE only if native count confirms | PASS | -0.00122325 | -0.00332655 | NO_OP |

All three projected representations pass the existing full integrity checks, but both the frozen planner and retained Beta.2 eligibility formula reject them. The formula includes execution, both $0.001 count reservations, 100 ms latency valuation and the full 512-token output bound without credit for avoided counterfactual output. The 100 ms value is an offline scenario, not a measured new cohort P95.

**The blocker cannot be fixed by calibration alone.** At 3,500 original tokens, 40% duplicates remove at most 1,400 tokens; even at 4,095 they remove at most 1,638. The unchanged minimum is 2,000. Moreover the optimistic input-only saving at 3,500/40% is $0.00105, below the retained $0.002 count reservations before execution, output and latency. No economic or safety threshold was lowered.

P1 latency remains independently verified: medium P95 220.7 ms, large 308.5 ms, very-large 376.3 ms. No latency remediation/benchmark was reopened. Optimization capacity was not activated for this ineligible cohort.

## Tests and retained state

Targeted distinct tests: **243 passed, 0 failed, 0 skipped**. The 238-test focused run is merged with final profile/draft tests by test-module name and parameterized case name, removing duplicate invocations. Profile tests cover shared campaign caps; draft tests cover exact unit counts, full integrity and economic exclusion. No full regression suite ran. Evidence: `targeted-tests.xml`, `profile-tests.xml`, `status.json`.

Frozen/source/policy/ledger preservation checks: **233 passed, 0 failed**. RC1 changed: **NO**. Operational Beta.2/P1 report unchanged. Live beta optimization and approval stay OFF; shutdown stays ON. External/custom callback isolation is unchanged.

Current shared lifetime reservation: **$0.34762798**, within $1. Nine NO_OP count/generation pairs reserve at most **$0.05392125**. The existing shared ledger enforces unchanged $0.02/request, $0.10/hour, $0.25/day, $1/lifetime and daily-admission caps; a conservative campaign check precedes key entry. Reservations are retained, with no inferred count-endpoint price, free-tier discount or refund.

The current live run STOPPED on a provider HTTP error while attempting generation 7 (SiriusX streaming). Three initial DIRECT requests reported exactly 3,984 prompt tokens each, matching native counts. One complete DIRECT/SiriusX streaming pair passed body/model/input-accounting/quality checks; the next DIRECT streaming request also passed. Overall nine-call parity and streaming calibration remain UNVERIFIED. The original observer did not retain the failing HTTP status; it is unknown, not inferred as a rate limit. Seven count attempts and seven generation attempts were reserved: six generations succeeded and the seventh failed. No automatic retry or further live call was made.

No optimized mini-tranche is ready or approved, even if a later manual NO_OP calibration succeeds. No deployment, expanded budget, new provider, policy weakening or additional investigation of the old model.

**P2 cache rule: verified offline. Optimized pre-flight: BLOCKED BY ECONOMICS.**
