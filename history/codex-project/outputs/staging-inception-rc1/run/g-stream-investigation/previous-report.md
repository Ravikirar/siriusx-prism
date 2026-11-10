# STAGING_REPORT_RC1

FUNCTIONAL STAGING: NOT_PASSED

ECONOMIC CALIBRATION: BLOCKED BY PROVIDER ACCOUNTING

CONTROLLED STAGING GATE: NOT PASSED

| Measurement | Result |
|---|---|
| Functional parity | NOT_PASSED |
| Provider latency | UNRESOLVED |
| Nonstream functional parity | PASSED |
| Direct accounting repeatability | VARIABLE; see ranges below |
| SiriusX accounting repeatability | VARIABLE; see ranges below |
| Request-body parity | PASSED |
| Quality checks | 16 new PASS / 0 new FAIL; 14 prior PASS retained |
| Streaming | PARTIAL |
| Validated streaming observations | 7 |
| Failed/unresolved streaming observations | 1 |
| Cache-trial observations | 0 |
| Budget used | 74/100 attempts; $0.02884835/$1 estimated/reserved |
| Economic calibration status | UNVERIFIED — BLOCKED BY PROVIDER ACCOUNTING |
| Optimization / deduplication / semantic compression | DISABLED |
| Automatic retries | NONE |
| Stop reason | TIMEOUT |

The original 30-second timeout was a DIRECT provider-diagnostic event, before SiriusX handled that case. A later strict run successfully completed direct F and other cases but stopped on an input-count discrepancy; its successful calls are retained. Only the explicitly authorized nonstream F pair has a 90-second external wall-clock observation deadline. All other new observations keep 30 seconds. RC1's upstream timeout remains 30 seconds and can stop a gateway request earlier. No timeout is silently retried. A passing pair describes this sample, not a provider latency guarantee.

The checkpoint investigation stopped on DIRECT streaming A with STREAM_INVALID before its SiriusX pair. The retained metadata does not identify the precise live parser failure. Offline regression reproduced an external-harness bug with nullable tool fields; the harness parser now handles those compatible optional values, preserves partial tool arguments, and still rejects malformed types. This is a plausible cause, not confirmation of what the discarded live response contained. No RC1 code changed. The failed attempt and reservation are retained; any replay requires a separate manual run. The stopped run did not establish overall functional parity; a subsequent manual continuation must complete streaming before it can pass. [Compatible delta field types](https://github.com/openai/openai-python/blob/main/src/openai/types/chat/chat_completion_chunk.py), [Inception streaming contract](https://docs.inceptionlabs.ai/capabilities/streaming).

The user approved one manual stream continuation. Its first local dispatch was blocked by the sandbox before receiving an HTTP response (NETWORK_ERROR); an unauthenticated TLS probe failed with PermissionError in that sandbox and passed on the permitted execution path. The blocked dispatch and full reservation remain archived in run/checkpoint-stream-continuation; no provider retry loop was added. The approved continuation ran on the permitted path. Seven stream observations passed: A, E and F on both routes, plus G DIRECT. G SIRIUSX returned HTTP 200 but reached the unchanged 30-second wall-clock deadline without a validated stream or usage. That attempt is retained as TIMEOUT/UNKNOWN and was not retried. The six remaining cache trials were not sent. This does not identify whether provider, network or gateway behavior caused the G timeout; provider-route latency remains unresolved. Full functional staging is NOT PASSED.

Request hashes and lengths cover the external client's dispatched synthetic bodies (direct provider or gateway ingress). The F pair must match byte for byte. They are not live captures of the gateway's internal TLS hop. The unchanged frozen image separately passed 22 mocked upstream byte-preservation checks. SHA-256 is restricted to this explicitly authorized public synthetic corpus; raw bodies, customer content, credentials, outputs and arbitrary returned model strings are not retained. Missing reasoning counts remain unknown, not zero.

## Input accounting for identical nonstream payloads

Percentage spread = (maximum − minimum) / minimum × 100. Different cases, stream modes and synthetic cache-trial prefixes are never pooled. These small observed ranges are not statistical confidence intervals. No fixed offset, normalization or token-saving claim is applied.

### Case B: original six-call diagnostic

| Route | Samples | Minimum | Maximum | Median | Absolute spread | Percentage spread |
|---|---|---|---|---|---|---|
| DIRECT | 3 | 2302 | 2355 | 2312 | 53 | 2.3023% |
| SIRIUSX | 3 | 2272 | 2331 | 2331 | 59 | 2.5968% |

SiriusX samples inside the observed direct range: 2; outside: 1. This does not establish the cause of variation or billing correctness.

### Case B: expanded diagnostic plus verified checkpoint samples

| Route | Samples | Minimum | Maximum | Median | Absolute spread | Percentage spread |
|---|---|---|---|---|---|---|
| DIRECT | 5 | 2265 | 2355 | 2312 | 90 | 3.9735% |
| SIRIUSX | 4 | 2272 | 2331 | 2331.0 | 59 | 2.5968% |

SiriusX samples inside the observed direct range: 4; outside: 0. This does not establish the cause of variation or billing correctness.

### Case F: verified checkpoint and explicit nonstream pair

| Route | Samples | Minimum | Maximum | Median | Absolute spread | Percentage spread |
|---|---|---|---|---|---|---|
| DIRECT | 2 | 197 | 203 | 200.0 | 6 | 3.0457% |
| SIRIUSX | 1 | 195 | 195 | 195 | 0 | 0.0000% |

SiriusX samples inside the observed direct range: 0; outside: 1. This does not establish the cause of variation or billing correctness.

F has only one nonstream SiriusX sample; repeatability on that route cannot be determined. Its count falls outside the two direct observations' range, so overlap seen for B must not be generalized to all requests. The F bodies still matched exactly and quality passed.

## New observation metadata

| Case | Route | Stream | HTTP | Wall ms | TTFT ms | Prompt | Cached | Completion | Reasoning | Total | Returned model | Bytes | SHA-256 | Quality | Error |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| F | DIRECT | False | 200 | 1277.942 | UNKNOWN | 203 | 0 | 30 | 0 | 233 | mercury-2.5 | 438 | 3346775ac5506c971b24b3931488947da7b4d04a924e9c252b8d1dad1accfe63 | PASS | NONE |
| F | SIRIUSX | False | 200 | 1100.532 | UNKNOWN | 195 | 0 | 83 | 0 | 278 | mercury-2.5 | 438 | 3346775ac5506c971b24b3931488947da7b4d04a924e9c252b8d1dad1accfe63 | PASS | NONE |
| D | SIRIUSX | False | 200 | 836.372 | UNKNOWN | 769 | 0 | 6 | 0 | 775 | mercury-2.5 | 3163 | b86608e6283d1cf49a0cf65007f064302e86bb3fc92fb45d35423b8af130ca40 | PASS | NONE |
| E | SIRIUSX | False | 200 | 1039.61 | UNKNOWN | 276 | 0 | 28 | 0 | 304 | mercury-2.5 | 570 | de40fbbcd06d47e79b56a6718e7a2f08a95dddf5e8fc025dc37e6b421914868e | PASS | NONE |
| E2 | SIRIUSX | False | 200 | 753.945 | UNKNOWN | 330 | 0 | 5 | 0 | 335 | mercury-2.5 | 788 | 0d58562d77214fdb3b65410507c7bd0529157ce9f644f0ed2d88cb77f09932a0 | PASS | NONE |
| G | SIRIUSX | False | 200 | 739.582 | UNKNOWN | 16 | 0 | 10 | 0 | 26 | mercury-2.5 | 233 | d7002233e62ca664dde257f29492ae0cd59bfa135b1d22c73ba25b1c7838975b | PASS | NONE |
| H | SIRIUSX | False | 200 | 827.392 | UNKNOWN | 33 | 0 | 5 | 0 | 38 | mercury-2.5 | 294 | ca0722bc2713dcbc32c26f9a11e2bb6a9e2c1d1f03e86200254c2047fe807028 | PASS | NONE |
| I | SIRIUSX | False | 200 | 762.119 | UNKNOWN | 41 | 0 | 6 | 0 | 47 | mercury-2.5 | 271 | c641c662e118bfdc0d3f09269fd5c29a7a274a8f6a72cc26e49996a88b384a1e | PASS | NONE |
| J | SIRIUSX | False | 200 | 781.664 | UNKNOWN | 50 | 0 | 3 | 0 | 53 | mercury-2.5 | 313 | 3b84213f51346307c0cbab47d0d0ab2fbf854f50997991a347d660e7668689b3 | PASS | NONE |
| A | DIRECT | True | 200 | 1068.611 | 1062.559 | 13 | 0 | 3 | 0 | 16 | mercury-2.5 | 251 | 6e619686b032593390f8a41db6f211da7d5deee83e45d5d5d364eb93f8307878 | PASS | NONE |
| A | SIRIUSX | True | 200 | 825.214 | 810.073 | 13 | 0 | 3 | 0 | 16 | mercury-2.5 | 251 | 6e619686b032593390f8a41db6f211da7d5deee83e45d5d5d364eb93f8307878 | PASS | NONE |
| E | DIRECT | True | 200 | 1415.506 | 1400.123 | 271 | 0 | 28 | 0 | 299 | mercury-2.5 | 609 | 17dac14421b14911f6dd956b150094fe0085ad9343f76c71cc10534fbb25c042 | PASS | NONE |
| E | SIRIUSX | True | 200 | 938.034 | 910.989 | 276 | 0 | 28 | 0 | 304 | mercury-2.5 | 609 | 17dac14421b14911f6dd956b150094fe0085ad9343f76c71cc10534fbb25c042 | PASS | NONE |
| F | DIRECT | True | 200 | 1029.646 | 1022.27 | 195 | 0 | 57 | 0 | 252 | mercury-2.5 | 477 | 683eeed2c796b0e3ea5a3aca89815f8874ab8dafa00bc0deb3025a99636f8683 | PASS | NONE |
| F | SIRIUSX | True | 200 | 1090.23 | 1074.793 | 202 | 0 | 51 | 0 | 253 | mercury-2.5 | 477 | 683eeed2c796b0e3ea5a3aca89815f8874ab8dafa00bc0deb3025a99636f8683 | PASS | NONE |
| G | DIRECT | True | 200 | 1005.843 | 1001.001 | 16 | 0 | 12 | 0 | 28 | mercury-2.5 | 272 | 0729b700dfb5f2b86cd8fb09efa268e57fc22107fdbfbb022dad93f273cfe6f2 | PASS | NONE |
| G | SIRIUSX | True | 200 | 30010.081 | UNKNOWN | UNKNOWN | UNKNOWN | UNKNOWN | UNKNOWN | UNKNOWN | UNKNOWN | 272 | 0729b700dfb5f2b86cd8fb09efa268e57fc22107fdbfbb022dad93f273cfe6f2 | UNKNOWN | TIMEOUT |

Reported usage is stored unchanged. Cached tokens and reasoning are subsets of input/output totals, not additional charges. Configured-rate amounts are reservations/estimates, not reconciled invoices or promotional-credit deductions. Provider accounting remains UNVERIFIED. Functional parity may pass independently; it does not clear economics, optimization, dedupe, infrastructure valuation or the final benign-request gate. Frozen RC1 is unchanged and this is not a production-readiness claim.
