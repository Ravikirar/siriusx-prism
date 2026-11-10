# SiriusX Prism — first optimized private mini-tranche

State: **STOPPED**. Exact gate: **PROVIDER_HTTP_ERROR**.

Fixed private synthetic experiment only; frozen RC1 and operational Beta.2 are untouched. No public deployment, semantic compression, model routing, lossy pruning or larger tranche. Global controls remain disabled/shut down; the separately authorized single-use driver is capped at six native Gemini generations and six fresh count operations, with no retries.

The existing planner/executor/evaluator/fallback and supervised one-shot OS processes run the optimization. Only fixed public synthetic case identifiers enter IPC, never a provider credential. READY admission never waits for worker startup. Fresh count/body/model receipts, cache exclusion, 2,000-token floor, protected unit/prefix/tool/schema integrity, current privacy and repricing are enforced before provider dispatch, including the original 500 ms ceiling.

[Cache documentation](https://ai.google.dev/gemini-api/docs/generate-content/caching), retrieved 2026-09-28: gemini-3.8-flash implicit minimum 4,096. This cohort also requires <=3,300, and no explicit/stateful cache reference. CACHE_INELIGIBLE is a specific cohort admission rule; **cache economics remain UNVERIFIED and no cache saving is claimed**.

Verified input saving means the observed native input-token differential priced at the configured [paid text snapshot](https://ai.google.dev/gemini-api/docs/pricing): $0.75/M input, $3.75/M output/thought tokens. It is not invoice confirmation. Output variation receives no input-saving credit. Output costs are reported separately. Modeled net uses configured execution billing and actual optimization-path latency at $0.001/second; its percentage denominator is the unchanged policy baseline input plus equal 512-output/thought allowances. Gross percentage uses baseline INPUT cost.

Fresh native count calls are nonbillable under the retained corrected accounting; they still consume shared admissions/attempts. Generation reservations remain fully held, including failures. The campaign maximum new reservation is $0.026370; the $1 lifetime cap is unchanged.

| Aggregate | Value |
|---|---:|
| stage | STOPPED |
| success | False |
| exact_gate | PROVIDER_HTTP_ERROR |
| generation_calls_attempted | 1 |
| generation_calls_completed | 0 |
| pairs_completed | 0 |
| optimized | 0 |
| noop | 0 |
| blocked | 0 |
| provider_errors | 1 |
| original_provider_input_tokens | 0 |
| optimized_provider_input_tokens | 0 |
| tokens_removed | 0 |
| weighted_reduction_percent | None |
| verified_provider_input_gross_saving_usd | 0 |
| verified_provider_input_gross_saving_percent | None |
| siriusx_execution_usd | 0 |
| configured_latency_penalty_usd | 0 |
| modelled_net_saving_usd | 0 |
| modelled_net_saving_percent | None |
| optimization_p50_ms | None |
| optimization_p95_ms | None |
| optimization_max_ms | None |
| quality_pass | 0 |
| quality_fail | 0 |
| privacy_incidents | 0 |
| tool_integrity_incidents | 0 |
| secret_incidents | 0 |
| provider_operations | 3 |
| cache_economics | UNVERIFIED |
| automatic_retries | 0 |
| rc1_changed | False |
| publicly_deployed | False |
| global_optimization_enabled | False |
| tests_passed | 36 |
| tests_failed | 0 |
| preservation_checks_passed | 260 |
| input_saving_verification | UNVERIFIED_NO_OPTIMIZED_MATCHED_PAIR |
| failed_provider_statuses | [{'pair': 'A', 'route': 'DIRECT', 'http_status': 503}] |

P95 here is the nearest-rank maximum of at most three optimized samples, not a population latency claim. Optimization timing includes local admission, worker/IPC, reconstruction/integrity, repricing, serialization, durable reservation and final dispatch checks. Native count observations and provider inference are separate preflight/upstream measurements. Provider TTFT begins at upstream dispatch; request TTFT adds optimization latency.

The preceding full regression remains 2,066 passed / 2 failed, with both affected tests passing unchanged focused reruns. This campaign does not erase those failures or claim production readiness. One representative mock benchmark measured 77.03 ms optimization and 5.54 ms transform; its timing gate passed, but Windows cleanup of its disposable mock SQLite directory raised a file-in-use error. The mock evidence and cleanup limitation are retained; the shared live ledger is never deleted. No second benchmark was run to conceal the warning.

## Pair A

Nominal density 65%; constructed density 75% context copies. Fresh ORIGINAL 3235, candidate TRANSFORMED 988, expected removals 2247. Cache state CACHE_INELIGIBLE. These are preflight counts, not completed generation usage.

NOT COMPLETED. No matched-pair usage, live optimization timing or verified saving is available.

| Operation | HTTP | Completed | Native count | Latency ms | Error |
|---|---:|---|---:|---:|---|
| COUNT | 200 | True | 3235 | 519.1422000061721 | None |
| COUNT | 200 | True | 988 | 753.8834000006318 | None |
| DIRECT | 503 | False | None | 9758.141300058924 | PROVIDER_HTTP_ERROR |

## Pair B

NOT COMPLETED. No matched-pair usage, live optimization timing or verified saving is available.

## Pair C

NOT COMPLETED. No matched-pair usage, live optimization timing or verified saving is available.

## Budget

{
  "before": {
    "beta_dispatches": 75,
    "beta_reserved_usd": "0.13847825",
    "lifetime_reserved_usd": "0.34762798",
    "cap_usd": "1.00"
  },
  "after": {
    "beta_dispatches": 78,
    "beta_reserved_usd": "0.14287325",
    "lifetime_reserved_usd": "0.35202298",
    "cap_usd": "1.00"
  }
}

No optimized generation was completed. Aggregate saving values of zero mean no demonstrated saving in this stopped run; economics and live optimized quality/latency remain UNVERIFIED. HTTP 503 returned no retained native generation usage. Its precise cause is unknown; the raw error body was not read or logged. The full generation reservation is retained because 503 is not treated as a verified nonbilling outcome. The failed live request ID was not retained: the observer previously captured safe IDs only for HTTP 200. That metadata ordering is corrected and mock-tested for future explicitly approved runs, without replaying this call. Do not invent the missing ID.

FIRST LIVE OPTIMIZATION: BLOCKED
Gate: PROVIDER_HTTP_ERROR.

# Retained previous beta report

# SiriusX Prism — Tranche 1 live checkpoint

SIRIUSX PRISM 0.1.0-beta.1

**PRIVATE BETA TRANCHE 1: PASSED**

**OPERATIONAL BETA: PASSED**

**OPTIMIZATION BETA: BLOCKED BY CACHE-ACCOUNTING POLICY**

Tranche is stopped. Requests 26–100 are not approved. Frozen RC1, the beta source and approved policy were not modified. No retries.

| Measurement | Value |
|---|---:|
| requests_attempted | 20 |
| successful | 13 |
| optimized | 0 |
| noop | 13 |
| fallbacks | 0 |
| blocked | 7 |
| errors | 0 |
| deduplication_eligible | 0 |
| deduplication_rejected_cache_primary | 0 |
| deduplication_cache_gate_binding | 14 |
| deduplication_rejected_insufficient_savings | 0 |
| deduplication_rejected_latency | 13 |
| deduplication_rejected_quality_policy | 0 |
| original_input_tokens_successful | 210222 |
| forwarded_input_tokens | 210222 |
| tokens_removed | 0 |
| original_input_tokens_all_counted | 642022 |
| provider_gross_saving_usd | 0 |
| modelled_net_saving_usd | -0.0484209929998643696 |
| modelled_net_saving_zero_latency_usd | -0.0266519 |
| baseline_provider_cost_model_usd | 0.06253950 |
| provider_cost_after_model_usd | 0.06253950 |
| execution_cost_model_usd | 0.0006519 |
| diagnostic_reservations_successful_usd | 0.026 |
| median_added_latency_ms | 1684.1125000501052 |
| p95_added_latency_ms | 2382.986299926415 |
| quality_PASS | 13 |
| quality_WARN | 0 |
| quality_FAIL | 0 |
| privacy_violations_observed | 0 |
| tool_integrity_failures_observed | 0 |
| secret_leaks_observed | 0 |
| best_optimized_request | N/A |
| median_optimized_request | N/A |
| worst_accepted_optimized_request | N/A |
| stop_reason | HARD_SPEND_CAP_REFUSAL |
| operational_tranche | PASSED |
| optimization_beta | BLOCKED_BY_CACHE_ACCOUNTING_POLICY |
| actual_invoice_spend | UNVERIFIED |
| automatic_retries | 0 |
| next_tranche_approved | False |

Reservations (not invoices):

```json
{
  "beta_dispatches": 47,
  "beta_reserved_usd": "0.09653950",
  "lifetime_reserved_usd": "0.30568923",
  "cap_usd": "1.00"
}
```

Primary rejection codes (not inferred causes):

```json
{
  "LATENCY_BUDGET_EXCEEDED": 13,
  "BETA_INVALID_REQUEST": 6,
  "BETA_SPEND_LIMIT_REACHED": 1
}
```

All admitted workloads use the original nine public fixture IDs, with JSON-schema output, preserved tool history, numerical/negation constraints and Hindi/emoji. Native cache usage missing from the provider remains UNKNOWN. Body hashes apply only to these public synthetic bodies, never customer prompts. TTFT is native upstream text timing; the validated client SSE is buffered. No paired TTFT delta is inferred.

Large fixtures may be refused by the unchanged 65,000-token ceiling after countTokens. That is a correctly enforced limit, not a completed generation. An hourly/daily/total reservation refusal stops collection rather than waiting around a cap or changing it. Modelled provider costs use configured rates and output bounds; gross NO_OP saving is zero and all configured overhead stays negative. Count reservations for blocked requests are retained in the spend ledger. Missing per-stage fields on blocked requests remain unmeasured.

The actual primary rejection may be LATENCY rather than CACHE: independent cache binding is derived only from the unchanged price formula at zero added latency. It is not relabelled as the planner reason. No optimized requests means best/median/worst optimized savings and break-even thresholds are N/A. Zero incidents means none observed in this tranche, not proof of general production safety.

Rollback: optimization disabled, live permission removed, dedicated client revoked, local server stopped, workers/provider client closed and in-process key cleared. Verify final-controls.json. Original historical ledger is unchanged; beta reservations are durable in siriusx-beta/run/spend.sqlite3.

## Independent post-run reconciliation

The hourly cap refused the 20th request's $0.00754925 generation reservation: $0.09653950 + $0.00754925 would exceed $0.10. Only its two $0.001 count reservations were committed. Six other large requests exceeded 65,000 tokens and were refused before generation. Collection stopped without retries or waiting around the limit. The 47 new provider operations reconcile as 34 countTokens calls and 13 generations; lifetime operations including staging are 192.

Thirteen completed requests forwarded 210,222 unchanged native input tokens; all native input accounting, byte-body/stable-prefix/tool parity and both server/client output-quality checks passed. Streaming and non-streaming completion counts are shown below. No deduplication was dispatched. All 13 primary rejection codes were LATENCY_BUDGET_EXCEEDED. Fourteen counted candidates independently fail the unchanged cache-conservative economics even at zero latency; that includes the budget-blocked last request. These are separate constraints, not 14 completed optimizations.

**Performance blocker:** median preparation overhead was 1,684.11 ms and nearest-rank P95 was 2,382.99 ms, both above the 500 ms eligibility ceiling. This did not bypass the guard: all requests remained NO_OP. The limited operational tranche pass does not meet the overall 100-eligible-request/private-beta economic or latency gate. That overall gate remains BLOCKED.

**Accounting scope:** completed-request gross saving is $0; net under the configured $0.001/s latency valuation is -$0.048420993, and zero-latency net is -$0.0266519. These aggregates cover 13 completed requests. The seven blocked requests retain another $0.008 in count reservations. Adding only that measured reservation cost yields -$0.056420993; this still excludes their unmeasured execution/latency, so it is not complete tranche TCO or invoice spend. Actual billing and cache discounts remain unverified. Native TTFT is available only for streaming; no paired TTFT delta is claimed.

Existing metadata does not contain blocked-stage timing or execution-cost estimates, so those values remain unmeasured rather than invented. The live provider outputs/keys were never recorded. Schema validation, fixed metadata fields, hash-only authentication, source integrity and independent reservation checks passed. This is evidence for the tested workload, not a claim of production readiness.

Independent checks: **463 passed, 0 failed**. Completed streams: **6**; non-stream completions: **7**. Run client revoked; live permission and optimization disabled; shutdown is active.

Completed-request cohort results:

| Size / duplicate density | Requests | Original tokens | Gross saving | Modelled net saving |
|---|---:|---:|---:|---:|
| small / 5–15% | 3 | 20811 | $0 | $-0.01136586 |
| medium / >30% | 2 | 53928 | $0 | $-0.00730819 |
| small / >30% | 2 | 14016 | $0 | $-0.00680493 |
| medium / 5–15% | 2 | 53928 | $0 | $-0.00807477 |
| small / 15–30% | 2 | 13930 | $0 | $-0.00732498 |
| medium / 15–30% | 2 | 53609 | $0 | $-0.00754227 |

All attempted large fixtures were outside the unchanged token ceiling, so there are no completed large-cohort results. Best/median/worst optimized requests and empirical break-even boundaries remain N/A. Requests beyond this stopped tranche require separate approval.

## Pre-flight checkpoint retained

# SiriusX Prism 0.1.0-beta.1 — private beta pre-flight

**PRIVATE BETA PRE-FLIGHT: READY**

**CONTROLLED PRIVATE BETA: BLOCKED** — live execution is not approved, the historical 145-attempt allocation is exhausted, and unknown cache accounting prevents positive economic eligibility for the calibrated 10–40% duplicate templates under the conservative beta policy. No live beta or 100-request batch has begun. No production-ready or public marketing claim is made.

## Tranche 1 authorization and key entry

Tranche 1 is explicitly approved for at most 25 requests under the unchanged policy and caps. The separate runner passed nine additional offline tests. The masked local Gemini key prompt is open; no beta provider calls have occurred. The historical ledger remains unchanged. No future tranche is approved. Live results are pending key entry, not PASSED.

## Release and verification

The beta operational layer is isolated in `siriusx-beta/` and packaged in `releases/v0.1.0-beta.1/`. Frozen RC1 source and artifacts were never edited. 99 frozen inventory files were checked in both source and release; all 202 copied baseline files also remain identical. The image retains the exact frozen parent layers.

Beta image: `sha256:c6624ffa6eab3654a6ae6ec65644a2dd25a300640a6b418f23e2c52fa0b9121e`. Frozen core image: `sha256:08ec96dae5e18e03722d23f4df570f79f4055f3d3f701bafb38802700fb2a0fe`. The operational release/health/telemetry version is 0.1.0-beta.1; the inherited core distribution is still 0.1.0-rc.1.

| Verification | Result |
|---|---:|
| Full Windows combined regression batch | 1,566 passed, 0 failed |
| Final beta Windows suite, including acceptance/rollback and active cancellation tests | 95 passed, 0 failed |
| Unique Python coverage: frozen 1,476 + final beta 95 | 1,571 passed |
| Packaged beta image, Linux, network disabled, UID 10001, read-only root | 95 passed (repeat coverage) |
| Frozen dashboard / beta dashboard | 16 / 5 passed |
| Unique Python + frontend total | **1,592 passed, 0 failed** |
| Integrity / deployment / operator-command checks | 423 passed, 0 failed |
| New live provider calls / new reserved spend | **0 / $0** |
| Known P0/P1 defects found in this tested synthetic scope | None observed |

The first restricted Windows attempt could not inspect a worker command line through CIM. The unchanged check passed with host inspection permissions, and the subsequent full combined host run passed. A wall-clock test initially assumed the cache rejection would occur before a latency rejection; under load the 500 ms guard correctly rejected earlier. The final test checks original forwarding and negative candidate value under either applicable hard gate. Final review found a gap in the new beta adapter: it checked client disconnect before generation but did not actively cancel native IO during the call. This was documented and fixed in the beta operational layer before live execution; targeted tests verify cancellation, response cleanup, scrubbed keys and retained reservations. No frozen runtime defect was discovered or modified. One inherited FastAPI TestClient deprecation warning remains, with no dependency changes.

JUnit evidence and the content-blind check inventory are in `releases/v0.1.0-beta.1/verification/`. Distinct-test counts do not double-count the Linux repeat or beta reruns.

## Prepared controls

Loopback/private-container publishing; hidden key input; salted scrypt access verifiers; operator template allowlists; revocation rechecked at every dispatch; 4 requests/minute/client; 1 active request and 2 queued; 5-second pending/body deadline; frozen killable one-shot worker supervision; native provider operations bounded to 30 seconds; 2 KiB incoming template and 64 KiB result bounds; and no automatic retries are configured and tested.

SQLite reservations are committed before every native count or generation dispatch. Per-request/hour/day/total limits are $0.02/$0.10/$0.25/$1.00, with the historical $0.20914973 included in the total. Failed or canceled attempts retain reservations. The historical metadata ledger is hash-pinned and rechecked before dispatch; changed history fails closed. The hard cap applies to configured estimated/reserved spend, not a verified invoice ceiling. Diagnostic count fees and invoices remain unreconciled.

Only the previously tested nine public synthetic templates are allowlisted. Client-supplied prompts/documents/extensions are rejected. Internal/development customer-content adapters are not enabled. NO_OP and exact, permissioned full-unit DEDUPLICATE are the only strategies; lossy transformations, routing, pruning and native compaction remain absent from this path.

Deterministic numeric/negation/constraint/template/JSON/tool/provenance/protected-anchor checks run before any transformed representation is sent, including to countTokens. The frozen planner/executor/evaluator/fallback rules remain in use. Native counts are bound to the actual validated transformed body, and a second economic reprice immediately before generation includes reservation time, full measured preparation, modelled execution and configured latency penalty. Rollback is rechecked after reservation and selects the original within a reservation that already covers its upper cost.

The metadata dashboard shows request outcomes, before/after counts, strategies, gross/execution/preflight/net models, zero-latency sensitivity, added latency percentiles, quality/fallbacks and observed cohorts. Negative values remain visible. Cached input and missing TTFT deltas stay unknown, not zero. No raw content, provider keys, access tokens, embeddings, tool payloads or stack traces enter the telemetry schema. Authentication secrets are never baked into images or dashboard HTML.

## Failure injection

| Event | Result |
|---|---|
| Provider timeout | Fixed timeout error; retained reservation; no retry; beta stop |
| Provider 429 / 500 / invalid credentials | Fixed upstream error; response body discarded; no secret echo or retry; beta stop |
| Network disconnect / interrupted SSE | Fixed failure or cancellation; response cleanup; no fabricated completion |
| Client disconnect before/during generation | No new generation after disconnect; active IO canceled and closed; reservations retained |
| Optimizer exception | Frozen raw fallback only with current permitted original route |
| Evaluator exception | Same frozen routing gate; transformed body withheld |
| Quality / integrity failure | Transformed body never sent; permitted raw only; beta stops on quality failure |
| Worker timeout / crash | Kill/reap and bounded recovery verified |
| Worker saturation / queue deadline | Structured capacity refusal; bounded admission |
| Spending cap | BETA_SPEND_LIMIT_REACHED before provider dispatch |
| Privacy / route revocation and user bypass | STOP; bypass cannot defeat either hard gate |
| Rollback after spend reservation | Original body chosen; stale optimized body never dispatched |
| Native SSE UTF-8/event fragmentation | All split positions and 100 seeded chunkings retain Unicode/content; malformed/truncated streams fail |

## Live beta measurements — not started

| Metric | Current value |
|---|---:|
| Requests attempted / eligible / optimized / NO_OP | 0 / 0 / 0 / 0 |
| Fallbacks / failures / provider errors | 0 / 0 / 0 |
| Original / forwarded / removed input tokens | 0 / 0 / 0 |
| Weighted token reduction | N/A — no beta samples |
| Baseline / optimized provider cost | Not measured |
| Provider gross saving / percentage | Not measured |
| SiriusX execution / diagnostic cost | Not measured |
| Modelled net saving / percentage | Not measured |
| Median / P95 added latency | N/A |
| TTFT delta | N/A — no paired beta baseline |
| Quality PASS / WARN / FAIL | 0 / 0 / 0 |
| Privacy / tool-integrity / secret incidents | No live observations; injected tests passed |
| New beta spend | $0 |
| Historical charged or reserved spend | $0.20914973, 145 attempts |
| Remaining reservation budget under $1 total | $0.79085027 |
| Results by size / density | No beta observations |
| Best / median / worst accepted case | N/A |
| P10 / P50 / P90 saving | N/A |
| Rejection fractions | N/A — no live cohort |
| Break-even size / density / execution / latency valuation | Not established by beta data |

The old Gemini input accounting calibration and nine-pair quality results remain valid separate staging evidence. The prior best case (68,249 → 41,049 tokens, $0.006800 conditional uncached gross saving) is not a beta sample, invoice reconciliation, universal average or proof of cache economics. Its earlier warm execution model excluded diagnostic count reservations; beta accounting explicitly includes them.

Inception remains separate: **Functional staging: PASSED; Economic calibration: BLOCKED BY PROVIDER ACCOUNTING**.

## Predefined live pass gate and remaining limits

The live gate is frozen before results: **100 economically eligible requests**, zero privacy/tool violations/known silent quality failures/secret incidents, no P0/P1 issue, positive aggregate gross and modelled net at the configured nonzero valuation, P95 added overhead ≤500 ms, all caps respected and frozen fallbacks/rollback verified. No discretionary sample-size exception is used. Any safety or unexpected provider/accounting event stops collection. The target does not override spend ceilings.

Defaults, measured evidence and policy choices are separately documented in `siriusx-beta/README.beta.md`. Native token preflights, auth/admission and one-shot startup can erase savings or exceed the latency ceiling. Timing ends at validated provider completion and excludes final telemetry fsync/response serialization; the execution model is not full gateway TCO. Buffered client SSE deliberately waits for output validation, so native TTFT is not client TTFT. Default 65,000-token caps exclude the largest earlier cases and limit cohort coverage. Service admission/rate state is process-local: deploy one replica/state ledger, never simultaneous Windows/container instances or legacy live runners against this allocation.

Unknown cache accounting is not normalized, treated as zero, given a fixed offset, or bypassed. The safe lower-bound calculation makes the tested admitted densities NO_OP. The 100-eligible-request target is therefore currently blocked. Reliable cache/provider billing evidence and explicit approval of a new beta attempt allocation are required before meaningful live optimization can proceed; do not silently lower safeguards or pass criteria.

One-command rollback: `siriusx-beta/beta.ps1 rollback`. Complete dispatch shutdown: `beta.ps1 shutdown`, then stop the server terminal or compose service to close connections, clear the in-process key and reap workers. Both CLI controls were exercised in a temporary pre-flight state, not the live ledger. Local enrollment/serving use hidden prompts; no user key was used during this work.

**PRIVATE BETA PRE-FLIGHT: READY** — stopping here as requested in Stage 7, section 29. No live batch, optimization dispatch, public deployment or marketing has begun.
