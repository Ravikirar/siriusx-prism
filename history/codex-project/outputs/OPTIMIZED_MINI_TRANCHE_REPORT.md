## Verified live checkpoint — stopped after two matched pairs

**FIRST LIVE OPTIMIZATION: BLOCKED BY PROVIDER AVAILABILITY**

Pairs A/B completed with native input-accounting, body/model binding, streaming and quality/integrity checks PASS. Pair C DIRECT returned HTTP 503; its optimized request was never sent. Both DIRECT 503 attempts are preserved as PROVIDER_TRANSIENT_503 with unknown root cause. No retry or further provider call was made.

Two-pair native input saving: **$0.00329025 (67.81%)**. Modeled matched-pair net: **$0.00298746840008385479 (34.37%)**. These savings cover completed pairs only; they exclude failed experimental attempts and do not establish whole-experiment profitability or invoice savings. Gross percentage uses baseline input cost; modeled net percentage uses the unchanged input plus equal output-allowance policy baseline. Cache economics remain UNVERIFIED.

| Pair | Original → forwarded | Removed | Optimization ms | Provider TTFT delta ms | Total request latency delta ms |
|---|---:|---:|---:|---:|---:|
| A | 3235 → 988 | 2247 | 115.78 | 3890.04 | 4007.99 |
| B | 3235 → 1095 | 2140 | 174.60 | -934.40 | -760.39 |

Provider latency varied: A was slower despite fewer input tokens; B was faster. Neither sample establishes general provider latency improvement. Local optimization stayed below 500 ms.

Combined generation attempts **6/7**, completions **4/6**. Completing a new matched C pair would require two more attempts, exceeding the current seven-attempt cap. Do not resume, reset a launcher or send unmatched optimized C traffic. Any further sequence requires new explicit operator authorization.

Conservative lifetime reservation: **$0.37399798/$1**. Both failed generation holds ($0.008790 combined) remain fully retained. Shared ledger was checked read-only. Frozen RC1, Beta.2 policy, safety thresholds and global disabled controls remain unchanged. 63 targeted tests remain passed; no full suite was rerun for this metadata-only verification.

# SiriusX Prism — manual mini-tranche continuation

State: **STOPPED**. Exact gate: **PROVIDER_TRANSIENT_503**.

Original DIRECT HTTP 503: **PROVIDER_TRANSIENT_503**. This classification does not establish its root cause. It is a provider availability event, not an optimization, quality, cache or economics failure. Its evidence and full $0.004395 hold are retained unchanged below. No failed attempt is erased.

Operator must manually start the separate one-use launcher. It authorizes exactly one replacement Pair A DIRECT, followed by its optimized match only on success, then B/C only after A passes. Combined hard caps: **7 attempted / 6 completed planned generations**, including the original failure. No automatic retries, deployment, frozen RC1 change, Beta.2 policy change or threshold changes.

Each original/candidate pair is counted before DIRECT and counted again after DIRECT before optimized dispatch. Native originals must be <=3,300 and <4,096, with no cache reference, >=2,000 removals, unchanged privacy, quality/integrity, READY-only capacity, economic checks and 500 ms full-path limit. Any gate failure stops the sequence; no live raw/NO_OP substitute is sent to continue it. Count calls reserve zero inference dollars but consume unchanged shared admissions. Up to six new generations reserve at most $0.026370 in the retained $1 ledger. Failed/ambiguous holds stay charged against the cap.

Gross saving uses native provider input differences at the retained configured $0.75/M input rate. Output/thought variation is priced separately at $3.75/M and receives no input-saving credit. Modeled net retains execution cost and actual latency penalty; its percentage uses unchanged baseline input plus equal 512-output allowances. Cache economics remain UNVERIFIED; no cache-saving or invoice claim.

| Aggregate | Value |
|---|---:|
| stage | STOPPED |
| success | False |
| original_503_classification | PROVIDER_TRANSIENT_503 |
| exact_gate | PROVIDER_TRANSIENT_503 |
| combined_generation_attempts | 6 |
| combined_generation_completions | 4 |
| maximum_generation_attempts | 7 |
| maximum_generation_completions | 6 |
| completed_pairs | 2 |
| original_failed_reservation_usd | 0.004395 |
| gross_saving_usd | 0.00329025 |
| gross_saving_percent | 67.80525502318392581143740340 |
| modelled_net_saving_usd | 0.00298746840008385479 |
| modelled_net_percent | 34.36834512607253137762438884 |
| cache_economics | UNVERIFIED |
| tests_passed | 63 |
| tests_failed | 0 |
| tests_skipped | 0 |
| preservation_checks_passed | 260 |
| rc1_changed | False |
| beta2_policy_changed | False |
| automatic_retries | 0 |

## Pair A

Nominal duplicate cohort 65%; retained exact fixture density 75%. No new fixture resizing.

| Field | Value |
|---|---:|
| DIRECT input_tokens | 3235 |
| DIRECT output_tokens | 36 |
| DIRECT ttft_ms | 4183.397200074978 |
| DIRECT total_latency_ms | 4186.519599985331 |
| DIRECT status | 200 |
| SIRIUSX original_provider_tokens | 3235 |
| SIRIUSX transformed_provider_tokens | 988 |
| SIRIUSX actual_tokens_removed | 2247 |
| SIRIUSX actual_reduction_percent | 69.45904173106646058732612056 |
| SIRIUSX optimization_ms | 115.78459991142154 |
| SIRIUSX transform_ms | 5.953300045803189 |
| SIRIUSX worker_ms | 32.916099997237325 |
| SIRIUSX quality | PASS |
| SIRIUSX integrity_quality | PASS |
| SIRIUSX cache_state | CACHE_INELIGIBLE |
| SIRIUSX fallback_action | NONE |
| SIRIUSX ttft_ms | 8073.4338000183925 |
| SIRIUSX latency_ms | 8078.723800019361 |
| SIRIUSX http_status | 200 |
| SIRIUSX dispatched | True |
| SIRIUSX usage promptTokenCount | 988 |
| SIRIUSX usage cachedContentTokenCount | None |
| SIRIUSX usage candidatesTokenCount | 36 |
| SIRIUSX usage thoughtsTokenCount | None |
| SIRIUSX usage totalTokenCount | 1024 |
| Economics accepted | True |
| Economics reason | DEDUPLICATE_ACCEPTED |
| Economics monetary_thresholds_passed | True |
| Economics original_tokens | 3235 |
| Economics forwarded_tokens | 988 |
| Economics removed_tokens | 2247 |
| Economics baseline_input_usd | 0.00242625 |
| Economics optimized_input_usd | 0.00074100 |
| Economics baseline_output_reservation_usd | 0.00192 |
| Economics optimized_output_reservation_usd | 0.00192 |
| Economics incremental_output_reservation_usd | 0 |
| Economics count_tokens_reservation_usd | 0 |
| Economics execution_usd | 0.0000062 |
| Economics latency_penalty_usd | 0.00011578459991142154 |
| Economics other_fixed_reservation_usd | 0 |
| Economics baseline_total_usd | 0.00434625 |
| Economics optimized_total_usd | 0.00278298459991142154 |
| Economics provider_gross_saving_usd | 0.00168525 |
| Economics modelled_net_usd | 0.00156326540008857846 |
| Economics modelled_net_percent | 35.96814265374928869715271786 |
| Economics verified_input_gross_percent | 69.45904173106646058732612056 |
| Economics output_cost_direct_usd | 0.000135 |
| Economics output_cost_optimized_usd | 0.000135 |
| Economics cache_economics | UNVERIFIED_NO_CACHE_SAVING_CLAIM |
| Completed matched pair | True |

| Route | HTTP | Completed | Native count | Latency ms | Error |
|---|---:|---|---:|---:|---|
| COUNT | 200 | True | 3235 | 1145.8362999837846 | None |
| COUNT | 200 | True | 988 | 1061.2770000007004 | None |
| DIRECT | 200 | True | None | 4186.541600036435 | None |
| COUNT | 200 | True | 3235 | 1068.8767000101507 | None |
| COUNT | 200 | True | 988 | 2882.81320000533 | None |
| SIRIUSX | 200 | True | None | 8078.74550006818 | None |

## Pair B

Nominal duplicate cohort 70%; retained exact fixture density 70%. No new fixture resizing.

| Field | Value |
|---|---:|
| DIRECT input_tokens | 3235 |
| DIRECT output_tokens | 49 |
| DIRECT ttft_ms | 4788.103000028059 |
| DIRECT total_latency_ms | 4793.154399958439 |
| DIRECT status | 200 |
| SIRIUSX original_provider_tokens | 3235 |
| SIRIUSX transformed_provider_tokens | 1095 |
| SIRIUSX actual_tokens_removed | 2140 |
| SIRIUSX actual_reduction_percent | 66.15146831530139103554868624 |
| SIRIUSX optimization_ms | 174.59700000472367 |
| SIRIUSX transform_ms | 11.711500003002584 |
| SIRIUSX worker_ms | 64.944599987939 |
| SIRIUSX quality | PASS |
| SIRIUSX integrity_quality | PASS |
| SIRIUSX cache_state | CACHE_INELIGIBLE |
| SIRIUSX fallback_action | NONE |
| SIRIUSX ttft_ms | 3853.7045000120997 |
| SIRIUSX latency_ms | 3858.1721000373363 |
| SIRIUSX http_status | 200 |
| SIRIUSX dispatched | True |
| SIRIUSX usage promptTokenCount | 1095 |
| SIRIUSX usage cachedContentTokenCount | None |
| SIRIUSX usage candidatesTokenCount | 49 |
| SIRIUSX usage thoughtsTokenCount | None |
| SIRIUSX usage totalTokenCount | 1144 |
| Economics accepted | True |
| Economics reason | DEDUPLICATE_ACCEPTED |
| Economics monetary_thresholds_passed | True |
| Economics original_tokens | 3235 |
| Economics forwarded_tokens | 1095 |
| Economics removed_tokens | 2140 |
| Economics baseline_input_usd | 0.00242625 |
| Economics optimized_input_usd | 0.00082125 |
| Economics baseline_output_reservation_usd | 0.00192 |
| Economics optimized_output_reservation_usd | 0.00192 |
| Economics incremental_output_reservation_usd | 0 |
| Economics count_tokens_reservation_usd | 0 |
| Economics execution_usd | 0.0000062 |
| Economics latency_penalty_usd | 0.00017459700000472367 |
| Economics other_fixed_reservation_usd | 0 |
| Economics baseline_total_usd | 0.00434625 |
| Economics optimized_total_usd | 0.00292204700000472367 |
| Economics provider_gross_saving_usd | 0.00160500 |
| Economics modelled_net_usd | 0.00142420299999527633 |
| Economics modelled_net_percent | 32.76854759839577405809605982 |
| Economics verified_input_gross_percent | 66.15146831530139103554868624 |
| Economics output_cost_direct_usd | 0.00018375 |
| Economics output_cost_optimized_usd | 0.00018375 |
| Economics cache_economics | UNVERIFIED_NO_CACHE_SAVING_CLAIM |
| Completed matched pair | True |

| Route | HTTP | Completed | Native count | Latency ms | Error |
|---|---:|---|---:|---:|---|
| COUNT | 200 | True | 3235 | 3665.940499980934 | None |
| COUNT | 200 | True | 1095 | 4865.819399943575 | None |
| DIRECT | 200 | True | None | 4793.174399994314 | None |
| COUNT | 200 | True | 3235 | 1252.4905001046136 | None |
| COUNT | 200 | True | 1095 | 998.6831999849528 | None |
| SIRIUSX | 200 | True | None | 3858.1920000724494 | None |

## Pair C

Not completed. No matched-pair saving or live optimization result is established.

| Route | HTTP | Completed | Native count | Latency ms | Error |
|---|---:|---|---:|---:|---|
| COUNT | 200 | True | 3235 | 571.4824000606313 | None |
| COUNT | 200 | True | 988 | 843.9632999943569 | None |
| DIRECT | 503 | False | None | 2807.046700036153 | PROVIDER_HTTP_ERROR |

## Retained budget

```json
{
  "before": {
    "beta_dispatches": 78,
    "beta_reserved_usd": "0.14287325",
    "lifetime_reserved_usd": "0.35202298",
    "cap_usd": "1.00"
  },
  "after": {
    "beta_dispatches": 93,
    "beta_reserved_usd": "0.16484825",
    "lifetime_reserved_usd": "0.37399798",
    "cap_usd": "1.00"
  }
}
```

36 original targeted tests passed. The representative supervised mock benchmark remains 77.03 ms (transform 5.54 ms), with its Windows disposable SQLite cleanup warning preserved. The earlier full regression initially had two failures; unchanged focused reruns passed. No full calibration/suite was restarted.

FIRST LIVE OPTIMIZATION: BLOCKED BY PROVIDER AVAILABILITY
PROVIDER AVAILABILITY BLOCKER

# Preserved original 503 report (unchanged)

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
