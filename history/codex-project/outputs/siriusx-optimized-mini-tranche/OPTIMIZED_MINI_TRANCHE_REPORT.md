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
