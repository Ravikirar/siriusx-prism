# P2 final preflight — count operations only

State: **PREFLIGHT_READY**. Model: gemini-3.8-flash. RC1 changed: NO. Deployment: NO.

Provider ORIGINAL/TRANSFORMED counts control qualification; heuristic counts cannot pass a live gate. All repeated RAG chunks are exact complete-unit copies; unique bay capacities, protected inventory quantities, dates, versions, negations, constraints, Hindi/Unicode, source provenance, tool exchange and JSON schema pass the existing deterministic executor/evaluator. The supplied system prefix and tools stay identical.

The new public synthetic fixtures can be revised after a SUCCESSFUL counting observation, to hit 3,150–3,300 and >=2,000 removals. These are new bodies, not retries of failed API operations. Every version remains in run/state.json. At most three versions per nominal case (18 counts total) are permitted; any HTTP/timeout/protocol failure stops the run without replay. Over-ceiling observations are recorded and rejected UNKNOWN => NO_OP; they never qualify or generate.

[Official cache evidence](https://ai.google.dev/gemini-api/docs/generate-content/caching), retrieved 2026-09-28: 4,096 tokens. Qualification requires original <=3,300 and <4,096, no explicit/stateful reference, both exact-body/model native receipts, >=2,000 actual removals, integrity PASS, preserved economic floors and 500 ms ceiling. Any unknown evidence stays NO_OP.

[Billing](https://ai.google.dev/gemini-api/docs/billing) and [native token API](https://ai.google.dev/api/tokens): only models.countTokens is called, with zero provider inference dollars. Each operation is durably recorded in the existing spend/attempt ledger; admissions/hour/day/total limits and old reservations remain. Generation and streaming-generation endpoints are absent from the harness. Keys remain only in the hidden terminal prompt and temporary request memory, never arguments/environment/files/logs/errors.

| Field | Nominal 65% | Nominal 70% | Nominal 75% |
|---|---:|---:|---:|
| Constructed density % | 75 | 70 | 75 |
| Original Gemini tokens | 3235 | 3235 | 3235 |
| Transformed Gemini tokens | 988 | 1095 | 988 |
| Actual removed | 2247 | 2140 | 2247 |
| Actual reduction % | 69.45904173106646058732612056 | 66.15146831530139103554868624 | 69.45904173106646058732612056 |
| Cache state | CACHE_INELIGIBLE | CACHE_INELIGIBLE | CACHE_INELIGIBLE |
| Cache reason | BELOW_DOCUMENTED_CACHE_MINIMUM | BELOW_DOCUMENTED_CACHE_MINIMUM | BELOW_DOCUMENTED_CACHE_MINIMUM |
| Baseline provider input cost $ | 0.00242625 | 0.00242625 | 0.00242625 |
| Optimized provider input cost $ | 0.00074100 | 0.00082125 | 0.00074100 |
| Gross saving $ | 0.00168525 | 0.00160500 | 0.00168525 |
| Execution cost $ | 0.0000033 | 0.0000033 | 0.0000033 |
| Configured latency penalty $ | 0.0001 | 0.0001 | 0.0001 |
| Modeled net saving $ | 0.00158195 | 0.00150170 | 0.00158195 |
| Modeled net saving % | 36.39804429105550762151279839 | 34.55162496404946793212539546 | 36.39804429105550762151279839 |
| Quality | PASS | PASS | PASS |
| Eligible | True | True | True |

Input price $0.75/M; equal output/thought allowance $0.00192 in both paths, no output saving credit. At configured 100 ms: execution $0.0000033, latency penalty $0.0001, count cost $0. Net = removed * $0.75/1,000,000 - $0.0001033. At exactly 2,000 removals: gross $0.0015, net $0.0013967; these exceed unchanged $0.0005/5% gross and $0.00025/3% net floors for this request size. At 500 ms, net at 2,000 removals is $0.0009851. No threshold is lowered.

P1 latency: PASS from retained medium/large/very-large P95 220.7/308.5/376.3 ms. Current integrity/count-only preparation introduces no deployed execution path. This is input-cost preflight, not observed generation/output-quality or realized saving proof. External countTokens observation latencies are retained separately in run/operations.json; they are not substituted for the retained supervised optimization-path benchmark. The earlier nine-call NO_OP generation calibration remains PARTIAL/STOPPED; this phase does not replay or complete it and does not claim full live generation/streaming parity.

2,000-token gate: PASS.

Cache gate: PASS.

Economics gate: PASS.

Latency gate: PASS from unchanged P1 evidence; 500 ms policy retained.

Targeted tests: 176 passed, 0 failed, 0 skipped. Preservation checks: 261 passed, 0 failed.

Provider operations this phase: 14; generation calls: 0; retries: 0. Conservative cap hold: $0.34762798 / $1.00.

Complete regression suite after native qualification: 2066 passed, 2 failed, 0 skipped; complete, one full run. Scope: frozen core/adversarial, Beta.1 operational, Beta.2, isolated dedupe/integrity remediation, new count-only preflight, and core/Beta.1/Beta.2 frontends. The additional historical profile/accounting tests were verified in the targeted phase; their fixed campaign reconciliation is not replayed against an extended live ledger.

The original full run has 2 failures and is retained unchanged. Only the affected tests were rerun: 2 passed, 0 remain failed/unverified. Current distinct regression outcomes: 2068 passed, 0 failed. No test source, application code, timeout, capacity or policy was changed for the rerun. The initial failures were a healthy isolated echo hitting its unchanged 500 ms deadline after saturation, and 24 rather than 25 expected concurrent callbacks starting. They did not reproduce in the focused run; their underlying cause is not established. This is not a claim that the single full run was clean or the system is production-ready.

P2 CACHE ELIGIBILITY: PASSED

P2 ECONOMICS: PASSED

OPTIMIZED MINI-TRANCHE PRE-FLIGHT: READY
