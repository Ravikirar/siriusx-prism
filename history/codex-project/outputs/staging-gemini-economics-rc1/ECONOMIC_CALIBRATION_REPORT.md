# Gemini economic calibration

INCEPTION — Functional staging: PASSED. Economic calibration: BLOCKED BY PROVIDER ACCOUNTING.

| Measurement | Result |
|---|---|
| provider | GEMINI |
| model | gemini-3.1-flash-lite |
| stage | ACCOUNTING_COMPLETE |
| functional_parity | PASSED |
| native_input_accounting | PASSED |
| request_semantic_parity | PASSED |
| streaming_parity | PASSED |
| output_quality_parity | PASSED |
| cached_token_reporting | UNVERIFIED_OR_UNREPORTED |
| economic_proof | NOT_RUN |
| production_optimization_enabled | False |
| new_provider_http_attempts | 22 |
| cumulative_provider_http_attempts | 109 |
| charged_or_reserved_usd | 0.05660973 |
| maximum_total_attempts | 113 |
| spending_cap_usd | 1.00 |
| account_billing_reconciliation | UNVERIFIED |
| stop_reason | NONE |

| Order | Operation | Route | Stream | HTTP | Count before | Prompt | Cached | Candidates | Thoughts | Total | Latency ms | TTFT ms | Quality | Error |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | COUNT | DIRECT | False | 200 | 2584 | UNREPORTED | UNREPORTED | UNREPORTED | UNREPORTED | UNREPORTED | 1134.4724490008957 | UNREPORTED | NOT_APPLICABLE | NONE |
| 2 | GENERATE | DIRECT | False | 200 | 2584 | 2584 | UNREPORTED | 9 | UNREPORTED | 2593 | 2675.6381410014 | UNREPORTED | PASS | NONE |
| 3 | COUNT | DIRECT | False | 200 | 2584 | UNREPORTED | UNREPORTED | UNREPORTED | UNREPORTED | UNREPORTED | 405.06400700178347 | UNREPORTED | NOT_APPLICABLE | NONE |
| 4 | GENERATE | DIRECT | False | 200 | 2584 | 2584 | UNREPORTED | 9 | UNREPORTED | 2593 | 1634.5965540022007 | UNREPORTED | PASS | NONE |
| 5 | COUNT | DIRECT | False | 200 | 2584 | UNREPORTED | UNREPORTED | UNREPORTED | UNREPORTED | UNREPORTED | 903.6788909979805 | UNREPORTED | NOT_APPLICABLE | NONE |
| 6 | GENERATE | DIRECT | False | 200 | 2584 | 2584 | UNREPORTED | 9 | UNREPORTED | 2593 | 2030.8910509993439 | UNREPORTED | PASS | NONE |
| 7 | COUNT | DIRECT | False | 200 | 2584 | UNREPORTED | UNREPORTED | UNREPORTED | UNREPORTED | UNREPORTED | 723.9717869997548 | UNREPORTED | NOT_APPLICABLE | NONE |
| 8 | GENERATE | DIRECT | False | 200 | 2584 | 2584 | UNREPORTED | 9 | UNREPORTED | 2593 | 1715.6634570019378 | UNREPORTED | PASS | NONE |
| 9 | COUNT | DIRECT | False | 200 | 2584 | UNREPORTED | UNREPORTED | UNREPORTED | UNREPORTED | UNREPORTED | 668.5325869984808 | UNREPORTED | NOT_APPLICABLE | NONE |
| 10 | GENERATE | DIRECT | False | 200 | 2584 | 2584 | UNREPORTED | 9 | UNREPORTED | 2593 | 9627.378184999543 | UNREPORTED | PASS | NONE |
| 11 | COUNT | DIRECT | True | 200 | 2584 | UNREPORTED | UNREPORTED | UNREPORTED | UNREPORTED | UNREPORTED | 786.09403000155 | UNREPORTED | NOT_APPLICABLE | NONE |
| 12 | GENERATE | DIRECT | True | 200 | 2584 | 2584 | UNREPORTED | 9 | UNREPORTED | 2593 | 9742.804738001723 | 9414.778400001524 | PASS | NONE |
| 13 | COUNT | SIRIUSX | True | 200 | 2584 | UNREPORTED | UNREPORTED | UNREPORTED | UNREPORTED | UNREPORTED | 916.1269269970944 | UNREPORTED | NOT_APPLICABLE | NONE |
| 14 | GENERATE | SIRIUSX | True | 200 | 2584 | 2584 | UNREPORTED | 9 | UNREPORTED | 2593 | 1879.7073800014914 | 1786.8531240019365 | PASS | NONE |
| 15 | COUNT | DIRECT | True | 200 | 2584 | UNREPORTED | UNREPORTED | UNREPORTED | UNREPORTED | UNREPORTED | 980.3150199986703 | UNREPORTED | NOT_APPLICABLE | NONE |
| 16 | GENERATE | DIRECT | True | 200 | 2584 | 2584 | UNREPORTED | 9 | UNREPORTED | 2593 | 5598.141663998831 | 5567.036821001238 | PASS | NONE |
| 17 | COUNT | SIRIUSX | True | 200 | 2584 | UNREPORTED | UNREPORTED | UNREPORTED | UNREPORTED | UNREPORTED | 890.7215200015344 | UNREPORTED | NOT_APPLICABLE | NONE |
| 18 | GENERATE | SIRIUSX | True | 200 | 2584 | 2584 | UNREPORTED | 9 | UNREPORTED | 2593 | 1987.4373760030721 | 1897.3937459995796 | PASS | NONE |
| 19 | COUNT | DIRECT | True | 200 | 2584 | UNREPORTED | UNREPORTED | UNREPORTED | UNREPORTED | UNREPORTED | 1180.7503089985403 | UNREPORTED | NOT_APPLICABLE | NONE |
| 20 | GENERATE | DIRECT | True | 200 | 2584 | 2584 | UNREPORTED | 9 | UNREPORTED | 2593 | 5014.212689999113 | 4897.465739999461 | PASS | NONE |
| 21 | COUNT | SIRIUSX | True | 200 | 2584 | UNREPORTED | UNREPORTED | UNREPORTED | UNREPORTED | UNREPORTED | 892.5935820006998 | UNREPORTED | NOT_APPLICABLE | NONE |
| 22 | GENERATE | SIRIUSX | True | 200 | 2584 | 2584 | UNREPORTED | 9 | UNREPORTED | 2593 | 2079.5400960014376 | 1885.9684240014758 | PASS | NONE |

Five DIRECT observations: `{"samples": 5, "minimum": 2584, "maximum": 2584, "median": 2584, "absolute_spread": 0, "percentage_spread": "0"}`.

Native counts are not normalized. Cached input is part of total prompt input and discounted once. Thinking tokens are priced with output once. Missing cache usage is retained as unknown; cost ranges are not invoices. Configurable paid-tier rates do not establish this key's billing tier. CountTokens reservations are retained pending billing evidence. No raw request/response, key, marketing claim or production optimization.

## Post-run verification and interpretation

Gemini live NO_OP calibration completed 2026-09-27. All 22 HTTP calls returned 200: five identical DIRECT generations, then three alternating DIRECT/SiriusX streaming pairs, each generation preceded by native countTokens. Every input count was 2,584; five DIRECT minimum/maximum/median were 2,584 with zero spread. All eleven quality checks and all three SiriusX outgoing-body checks passed. All six streamed generations passed, including Unicode and final native usage. Returned model: gemini-3.1-flash-lite throughout.

The launcher HARNESS_FAILED occurred before key entry or provider dispatch because cross-profile coordination lock directories were read-only. Only external staging mounts/error handling were repaired. Frozen RC1, production timeout semantics, privacy and fallback remain unchanged. The user explicitly authorized entering the supplied key; it was passed through hidden stdin, never commands, environment, files, URLs or logs. No automatic retry was used.

Native input-token accounting and functional parity PASSED for this synthetic request. Gemini omitted cachedContentTokenCount in every generation; absence is preserved as unreported. Exact paid-dollar accounting remains UNVERIFIED. The separate synthetic DEDUPLICATE proof is NOT RUN because cache interpretation and declared infrastructure/latency rates remain unresolved. Production optimization, semantic compression and model routing stay disabled. No measured dollar-saving or marketing claim is supported.

Shared ledger: 109 of 113 attempts, $0.05660973 estimated or reserved of the $1 cap. Gemini added 22 attempts / $0.0182545, including eleven retained $0.001 countTokens reservations, which are not an asserted endpoint charge. Four attempts remain only for the gated proof. Parent Inception and unused OpenAI ledgers are unchanged. Do not rerun or reset the completed Gemini journal.

All 44 Gemini tests passed on Windows and network-disabled frozen Linux; all 21 post-run metadata, ledger, privacy, lock-cleanup and frozen-inventory checks passed. Earlier verification for OpenAI (31), Inception (106) and frozen application (1,476) tests is retained, not claimed as rerun for this launcher repair. Inception remains separately Functional staging PASSED / Economic calibration BLOCKED BY PROVIDER ACCOUNTING.

Three sequential NO_OP streaming pairs do not establish a speedup: provider and connection latency vary. The configured-rate generation cost range across all eleven calls is $0.0008591–$0.0072545, not an account bill. See `run/live-calibration-verification.json` for body parity, timing differences and all 21 checks. Historical preparation-verification.json is retained as evidence of the zero-call preparation stage.
