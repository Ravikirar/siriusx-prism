# SiriusX Prism Beta.2 remediation — second offline revision

Generated 2026-09-27T10:55:53.996854+00:00. Beta.2 is prepared, **not deployed**. No new live provider calls, no Tranche 2 approval, no frozen RC1 edits.

**OPTIMIZATION BETA: BLOCKED BY LATENCY**

**OPTIMIZATION BETA: BLOCKED BY CACHE ACCOUNTING**

**PRIVATE BETA TRANCHE 2 PRE-FLIGHT: BLOCKED**

The authentication change improves NO_OP, but the complete dedupe cohort does not meet the unchanged 500 ms gate in repeated measurements. No evidence-backed cache-ineligible cohort exists for the configured Gemini Developer API model. Mock eligibility and conditional economics cannot authorize live Gemini deduplication.

## Required outcome fields

| Field | Finding |
|---|---|
| Local P95 before | Previous Beta.2 result 516.099 ms (historical benchmark); fresh stage-profile baseline: SMALL 606.710, MEDIUM 552.679, LARGE 519.573, DEDUPE 937.263 ms, including profile overhead |
| Local P95 after | Repeated minimally instrumented NO_OP worst 175.645 ms; complete dedupe worst 1296.577 ms; table below |
| Primary latency bottleneck | Before: scrypt authentication, stage P95 458–552 ms. After: complete worker transform plus parent processing; exact boundaries below |
| Changes made | Same-parameter scrypt backend, pinned optional dependencies; formal cache classifier; closed cache metadata; guarded uncached candidate accounting |
| Safety semantics changed | **NO**; privacy/route gates, revocation reads, integrity checks, spend caps, UNKNOWN exclusions and 500 ms ceiling retained |
| Cache classifier implemented | **YES**, all five states, matched provider/model/service, closed reason/source/confidence metadata |
| Provably cache-ineligible cohorts | **0 real Gemini**; below-minimum and cache-unsupported rules exercised using explicit TEST DATA only |
| Unknown-cache cohorts | Configured Gemini profile remains UNKNOWN; all 20 historical tranche attempts retained as UNKNOWN; client overrides rejected |
| Dedupe-eligible offline cases | **4 / 96**, large 64,000-token TEST DATA at 30/40% duplicates with ineligible/not-applicable mock evidence, quality PASS and 100 ms modeled latency |
| Rejected cases | **92 / 96**, including 24 over the 65,000-token admission cap; all UNKNOWN and eligible-with-unknown-economics cases excluded |
| Expected provider gross saving | Eligible TEST DATA conservative gross $0.004032–$0.005632; no cache or avoided-output credit |
| Expected modeled net saving | Eligible TEST DATA $0.0019287–$0.0035287 at 100 ms, after execution, $0.002 count reservations and latency penalty; not live savings |
| Tests | **1850 test cases**, including frozen core, Beta.1 operational, Beta.2 and both beta frontends |
| Passed | **1850** |
| Failed | **0** |
| RC1 changed | **NO**; 438 retention checks passed |
| Lifetime reservations | **$0.30568923**, 192 provider operations retained; no new operations |
| Deployment / live Tranche 2 | **NOT APPROVED**; live=false, optimization=false, shutdown=true retained |

## Repeated request-path benchmarks

| Run | Cohort | Median | P90 | P95 | P99 | Margin below 500 | Dedupe selected / 100 |
|---|---|---:|---:|---:|---:|---:|---:|
| 1 | SMALL | 69.920 | 81.036 | 85.572 | 116.741 | 414.428 | 0 |
| 1 | MEDIUM | 69.381 | 78.553 | 82.312 | 86.363 | 417.688 | 0 |
| 1 | LARGE | 107.077 | 164.191 | 170.845 | 209.381 | 329.155 | 0 |
| 1 | DEDUPE | 739.208 | 909.092 | 1005.492 | 1194.065 | -505.492 | 1 |
| 2 | SMALL | 127.481 | 154.554 | 159.968 | 166.899 | 340.032 | 0 |
| 2 | MEDIUM | 121.219 | 158.570 | 166.926 | 171.260 | 333.074 | 0 |
| 2 | LARGE | 136.122 | 172.994 | 175.645 | 192.660 | 324.355 | 0 |
| 2 | DEDUPE | 804.907 | 1091.985 | 1296.577 | 1381.746 | -796.577 | 3 |
| 3 | SMALL | 111.035 | 149.631 | 154.682 | 164.950 | 345.318 | 0 |
| 3 | MEDIUM | 122.457 | 156.223 | 162.018 | 167.734 | 337.982 | 0 |
| 3 | LARGE | 127.423 | 169.440 | 175.297 | 180.419 | 324.703 | 0 |
| 3 | DEDUPE | 794.559 | 1040.686 | 1125.345 | 1452.702 | -625.345 | 0 |

All three runs complete 100 small, 100 medium, 100 large and 100 dedupe-eligible synthetic attempts: **1,200 requests**. Every response passed output quality. All 300 dedupe transforms passed the existing integrity/fallback gate and post-execution repricing; slow candidates were rejected before mock generation. These are synthetic eligibility attempts, not 300 accepted optimizations. Only selected DEDUPLICATE rows have positive modeled net value.

The full local window is ASGI arrival through final client body, minus the mock provider's measured work. Authorization, current privacy/route rechecks, durable reservation/fsync, original token preflight, candidate preflight for dedupe, real supervised one-shot worker, evaluator, frozen pure planner, economics, repricing, telemetry fsync and response serialization remain inside. The first cold sample is included. No worker or integrity time is subtracted. The mock provider has no sockets, HTTP client or real credentials.

Rate/admission state is reset only in disposable benchmark databases before each timer; the authoritative ledger is untouched. Rate-wait time is excluded and the workload runs rapidly, so these measurements also exercise one-shot worker replenishment contention. They do not model real provider waits or future invoices. Stream and nonstream alternate; streaming remains bounded full-response quality gated.

The three stage-profile runs also complete 400 requests each, but dedupe P95 is 507.196, 574.223, 708.483 ms. Over 16,000 clone timing spans per dedupe request introduce observer cost. The separate minimally instrumented runs remove these spans and invoke the original worker; they still fail the gate. Run-window variability is material. Neither a favorable cohort nor a profiling correction is used to assert success.

The earlier 516.099 ms result covered NO_OP only. This revision adds a complete external dedupe demonstration with process isolation and every integrity check. Its timings cannot be compared directly to the historical NO_OP value or represented as a live deployment regression; no dedupe runtime was activated.

Detailed stage median/P90/P95/P99 and CPU values: [STAGE_PROFILE.md](siriusx-beta2-remediation/STAGE_PROFILE.md). Raw metadata and summaries are retained for every run. The earliest counter-monkeypatch experiment triggered frozen callable-integrity protection and STOP; its `invalid-before-*` files are explicitly excluded. Only the corrected `before-valid-*` profile enters this report.

## Small performance change and remaining costs

Authentication now derives exactly the same scrypt verifier with cryptography 50.0.1: N=16384, r=8, p=1, dklen=32, random 16-byte salt. Forty length/salt vectors match hashlib. Stored legacy verifiers authenticate; new verifiers remain readable by the original algorithm. Constant-time comparison, unknown-client work, revocation checks and raw-token exclusion are unchanged. No credential or customer-content cache was introduced. A backend failure rejects authentication; it does not downgrade the work factor.

Dependencies were copied from already installed bundled libraries into isolated test storage. Nothing was installed into the frozen runtime. Missing/unmatched acceleration uses the original hashlib work factor; the accelerated timings cannot be claimed for that fallback. The measured versions are pinned in Beta.2 requirements.

The fresh profile supports optimizing authentication first. Provider/pricing construction, parsing and dashboard publication do not explain the original tail, so no broad registry, telemetry or integrity rewrite was made. The complete dedupe worker still has substantial integrity/object-copying/analysis work. Third minimal run worker transform median/P95: 497.393/726.917 ms. Full supervised call median/P95: 551.300/890.781 ms. Per-sample supervision minus transform P95: 199.150 ms. This includes startup/import/IPC/cleanup, not a measured pure IPC number. Short CPU stages are quantized; minimal-run CPU excludes the child and is not labeled total CPU.

No checks were removed to shrink those figures. Optimization remains disabled. These results close the authentication bottleneck for NO_OP, **not** the complete optimization latency blocker.

## Evidence-based cache rules

CacheApplicability supports CACHE_BENEFIT_KNOWN, CACHE_ELIGIBLE, CACHE_INELIGIBLE, NOT_APPLICABLE and UNKNOWN. Its only public output is state, reason, source and confidence. Trusted rule identity must match provider, model and service. Unverified/mismatched/conflicting rules yield UNKNOWN. Estimates cannot prove a below-minimum classification. Known eligibility or observed cache benefit alone never authorizes destructive deduplication without economic accounting. A missing explicit-cache reference rules out explicit caching only; implicit caching must be independently excluded.

No prefix, one-shot workload and supported-disable conditions are accepted only when matching documented provider rules establish their applicability. A nonce, zero/missing cache usage and store=false alone remain UNKNOWN. False confidence or an UNKNOWN reason cannot masquerade as CACHE_INELIGIBLE. API clients cannot supply these fields; telemetry refuses arbitrary values and nested payloads.

The exact model [documentation](https://ai.google.dev/gemini-api/docs/models/gemini-3.1-flash-lite) lists caching support. Its context window is not an eligibility minimum. The reviewed [native cache guide](https://ai.google.dev/gemini-api/docs/generate-content/caching) does not establish an exact minimum for this configured model; no threshold is borrowed from another model. [Retention controls](https://ai.google.dev/gemini-api/docs/zdr) do not establish that store=false disables implicit caching. Forum observations are not authoritative negative-capability evidence. An image model with different capabilities cannot qualify this fixed tools/schema model. These are reasons evidence is insufficient, not a claim that an unknown minimum has a particular value.

Therefore **zero real Gemini cohorts** can bypass missing cache accounting offline. The classifier and [96-case matrix](siriusx-beta2-remediation/cache-matrix.json) demonstrate correct behavior under sealed local mock contracts, not a production no-cache assertion. The benchmark counts are TEST DATA derived independently from UTF-8 body byte length divided by five; they are not Gemini token normalization. Historical native Gemini values remain unchanged and separate.

## Economics and safety

The uncached candidate calculation retains configured Gemini snapshot prices and all existing floors/caps. Baseline lower cost credits original uncached input only. Optimized upper cost includes forwarded input plus the entire 512-token output reserve; no output saving is assumed. Execution uses the existing billing ceiling and request fee. Both $0.001 count reservations and the $0.001/second latency penalty are deducted once. No cache-loss surcharge is added to an already repriced target. At 100 ms, execution is $0.0000033 and latency penalty $0.0001. Matrix gross/net values are conditional estimates, not invoices.

Every newly eligible matrix density/state exercises frozen deterministic deduplication, numeric/negation/constraint/tool-chain/schema/entity/anchor/provenance/static-prefix integrity and privacy-aware fallback. Mutated amounts, negations, modal constraints, tool IDs, JSON schemas, entities, static prefixes and source provenance fail. Failed quality cannot use the optimized result; allowed original routes may raw-fallback, blocked routes STOP. UNKNOWN quality and over-limit latency cannot be overridden by token savings. Real UNKNOWN Gemini requests still present no transformation candidates to the frozen planner.

All existing adversarial, isolation, streaming fragmentation, Unicode, metadata redaction, authorization, disconnect, crash, revocation and spend tests remain in the regression run. Test harness collection was corrected to avoid loading Beta.1's copied core a second time; this changes no application or frozen file. Repeated target tests are not counted twice.

## Retained state and separate provider findings

Frozen RC1 source/release, frozen Beta.1 copy/application, approved config, ledger pins and existing tranche evidence pass read-only retention verification. The older Beta.2 archive is preserved; this revision is packaged separately under the same 0.1.0-beta.2 version. Its source/evidence hashes identify an offline overlay, not a new deployed core image. The previous [remediation report](siriusx-beta2-remediation/previous-remediation-report.md) preserves the earlier 935→516 result and timing reconstruction; no historical measurements are rewritten.

Inception remains **Functional staging: PASSED; Economic calibration: BLOCKED BY PROVIDER ACCOUNTING**. Gemini native NO_OP accounting calibration remains separately retained; missing cache evidence still blocks optimization. No provider retry or new request was made, no key was read, and no marketing or production-ready claim is made.

**STOP: no live Tranche 2 traffic or deployment. Both remaining blockers are explicitly retained.**
