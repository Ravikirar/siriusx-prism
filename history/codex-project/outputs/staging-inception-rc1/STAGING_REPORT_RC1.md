# STAGING_REPORT_RC1

SIRIUSX CONTEXT OPTIMIZER 0.1.0-rc.1

Verification: **106/106 external staging tests passed on Windows and Linux**. **1,476/1,476 application tests verified**: the restricted Windows run passed 1,475 and failed the process-command-line inspection because CIM returned no accessible command line. That unchanged security test passed with host inspection access. No application test was skipped, disabled or changed. A Starlette dependency deprecation warning remains; frozen dependencies were preserved. The six modified external Python/test files pass Ruff. [Final restoration, privacy and test evidence](run/completion-verified/final-verification.json).

FUNCTIONAL STAGING: PASSED

ECONOMIC CALIBRATION: BLOCKED BY PROVIDER ACCOUNTING

| Measurement | Result |
|---|---|
| Streaming G root cause | UNKNOWN |
| Streaming functional parity | PASSED |
| Request body parity | PASSED |
| SSE parser status | External observer only; RC1 opaque byte relay unchanged |
| Cache trials status | PASSED |
| Functional staging status | PASSED |
| Economic calibration status | BLOCKED BY PROVIDER ACCOUNTING / UNVERIFIED |
| Budget used | $0.03835523 estimated/reserved of $1 |
| Live attempts | 87/100 cumulative; 9 newly dispatched, 1 retained successful DIRECT observation |
| RC1 changed | NO |
| Optimization / deduplication / semantic compression | DISABLED |
| External bounded transient retries | 0; maximum one retry per step |

## Final outcome — 2026-09-27

| Required conclusion | Result |
|---|---|
| Functional parity | PASSED: prior nonstream/tool/JSON/code cases, prior A/E/F stream pairs, two G Unicode stream pairs, six cache requests |
| Provider latency | All ten final observations completed in 0.739–1.878 seconds. Historical DIRECT F timeout is a provider diagnostic event; historical G timeout cause remains UNKNOWN |
| Direct accounting repeatability | UNRELIABLE: identical B input counts span 2265–2355; identical K counts span 2305–2383 |
| SiriusX accounting repeatability | UNRELIABLE: identical B counts span 2272–2331; identical L counts span 2317–2370 |
| Request-body parity | PASSED: G identical across both routes; each cache route repeated identical bytes and prefixes; every SiriusX upstream body matched its prepared client body |
| Quality checks | Final ten observations PASS. Earlier QUALITY_FAIL remains in the historical receipts and fully reserved; cause UNKNOWN because its raw reply was discarded |
| Streaming | PASSED in final samples: DONE, valid SSE/UTF-8, complete usage, identical upstream/client byte totals, upstream synthetic quality witness PASS |
| Budget used | $0.03835523 estimated/charged/reserved; 87/100 attempts; $1 cap unchanged |
| Economic calibration status | BLOCKED BY PROVIDER ACCOUNTING; UNVERIFIED |

The final continuation dispatched nine calls with **zero retries**. It retained the already successful DIRECT G call rather than repeating it. Old stopped checkpoints, failures and reservations remain intact. No calls remain scheduled. The normal gateway has been restored; the temporary observer has been stopped.

The short G prompt reported 16 input tokens consistently in this sample. That does not resolve repeatability failures on larger identical B/K/L requests. The provider-reported cache hit is an observation, not proof of invoice or promotional-credit accounting. Optimization stays disabled; no economic saving or production readiness is claimed.

## Stream path and interpretation

The previous 30-second G timeout lacked path timestamps. A passing repeat cannot prove its cause. UNKNOWN means the historical timeout was not localized; no RC1 defect is established. Current functional checks and historical incident attribution are separate. Two successful identical G pairs are the minimal authorized repeatability check, not a latency guarantee. Only these G calls have an external 90-second total observation deadline. Cache calls retain the external 30-second deadline. RC1 ProviderHTTP timeout remains 30 seconds, with the original frozen policy and callback rules. The latest user instruction authorizes bounded external transient retries; the native gateway still never retries.

An external launcher surrounds the exact frozen image with HTTPX request/response/transport observers and ASGI receive/send observers. No shipped function, allowed callback type, provider endpoint, timeout, request data or authorization logic was replaced. Monotonic clocks are recorded independently on Linux client and Linux server processes; offsets/durations are computed only within each clock domain. HTTPX read chunks are transport segments, not TCP packet captures. Gateway forwarding timestamps measure completion of ASGI send, not physical network transmission. SSE parsing is solely in the external observer; production has no SSE parser. Observer CPU time is recorded.

| Order | Case | Route | HTTP | First provider/upstream byte ms | First client byte ms | TTFT ms | Completion ms | Quality | Error |
|---|---|---|---|---|---|---|---|---|---|
| 1 | G | DIRECT | 200 | 1050.978 | UNKNOWN | 1051.091 | 1053.859 | PASS | NONE |
| 2 | G | SIRIUSX | 200 | 1483.996 | 1512.791 | 1512.899 | 1523.910 | PASS | NONE |
| 3 | G | DIRECT | 200 | 781.969 | UNKNOWN | 782.065 | 787.893 | PASS | NONE |
| 4 | G | SIRIUSX | 200 | 995.863 | 1027.049 | 1027.183 | 1406.382 | PASS | NONE |
| 5 | K | DIRECT | 200 | 1128.653 | UNKNOWN | 1128.755 | 1132.660 | PASS | NONE |
| 6 | K | DIRECT | 200 | 1870.132 | UNKNOWN | 1870.248 | 1878.264 | PASS | NONE |
| 7 | K | DIRECT | 200 | 733.944 | UNKNOWN | 734.220 | 738.639 | PASS | NONE |
| 8 | L | SIRIUSX | 200 | 1162.253 | 1188.588 | 1188.741 | 1237.652 | PASS | NONE |
| 9 | L | SIRIUSX | 200 | 1375.477 | 1402.300 | 1402.400 | 1417.014 | PASS | NONE |
| 10 | L | SIRIUSX | 200 | 1341.123 | 1367.636 | 1367.822 | 1383.669 | PASS | NONE |

All individual monotonic stage timestamps, stage durations, framing counts/sizes, partial buffer lengths, boundary/UTF-8 split flags, terminator status, prepared outbound synthetic-body digest/length and fixed non-secret headers are in [state.json](run/completion-verified/state.json). A client digest describes prepared HTTPX request bytes; it does not prove successful transmission. A server outbound probe is available only if the SiriusX route actually runs. This records no prompt/output text, raw SSE, Authorization values, API keys, cookies or arbitrary exception strings.

## Functional gate

| Check | Evidence/result |
|---|---|
| Request parity | PASS |
| Non-stream parity | PASS (retained prior successes) |
| Stream parity | PASS: prior A/E/F pairs plus two G pairs |
| Tools | PASS (retained tool-call and tool-result history checks) |
| Unicode | PASS: two G pairs |
| Structured output | PASS (retained strict F nonstream and stream checks) |
| Failure handling | Offline timeout/cancellation/privacy regression evidence; failed live attempts reserved, never replayed |
| Cache functional behavior | PASS: six unchanged static-prefix calls |

## Economic accounting remains separate

Identical G streaming bodies are compared only with G; cache prefixes K and L differ intentionally by trial/route labels and are not pooled. Counts are recorded unchanged. The last SiriusX cache trial reported 759 cached input tokens. Cache hits demonstrate provider-reported reuse, not reconciled billing. No fixed token offset, normalized usage, optimizer savings or promotional-credit charge is claimed. Target-rate ledger estimates are not invoices. The dashboard retains its wider controlled/economic gate as NOT_PASSED and reports zero optimizer tokens avoided/savings.

| Order | Case | Route | Prompt | Cached | Completion | Reasoning | Total | Model | Body bytes | SHA-256 |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 | G | DIRECT | 16 | 0 | 11 | 0 | 27 | mercury-2.5 | 272 | 0729b700dfb5f2b86cd8fb09efa268e57fc22107fdbfbb022dad93f273cfe6f2 |
| 2 | G | SIRIUSX | 16 | 0 | 11 | 0 | 27 | mercury-2.5 | 272 | 0729b700dfb5f2b86cd8fb09efa268e57fc22107fdbfbb022dad93f273cfe6f2 |
| 3 | G | DIRECT | 16 | 0 | 12 | 0 | 28 | mercury-2.5 | 272 | 0729b700dfb5f2b86cd8fb09efa268e57fc22107fdbfbb022dad93f273cfe6f2 |
| 4 | G | SIRIUSX | 16 | 0 | 11 | 0 | 27 | mercury-2.5 | 272 | 0729b700dfb5f2b86cd8fb09efa268e57fc22107fdbfbb022dad93f273cfe6f2 |
| 5 | K | DIRECT | 2305 | 0 | 3 | 0 | 2308 | mercury-2.5 | 6061 | a454f218cb66d1e0a1f513c6123a7528951e114ec20c4a3ee8a6ff0f088b1d0e |
| 6 | K | DIRECT | 2383 | 0 | 3 | 0 | 2386 | mercury-2.5 | 6061 | a454f218cb66d1e0a1f513c6123a7528951e114ec20c4a3ee8a6ff0f088b1d0e |
| 7 | K | DIRECT | 2357 | 0 | 5 | 0 | 2362 | mercury-2.5 | 6061 | a454f218cb66d1e0a1f513c6123a7528951e114ec20c4a3ee8a6ff0f088b1d0e |
| 8 | L | SIRIUSX | 2370 | 0 | 5 | 0 | 2375 | mercury-2.5 | 6061 | 0394644ff0aaaf67534c5e71279ec5da347d20ccaa4a7e83b8573a1d9d434f47 |
| 9 | L | SIRIUSX | 2317 | 0 | 4 | 0 | 2321 | mercury-2.5 | 6061 | 0394644ff0aaaf67534c5e71279ec5da347d20ccaa4a7e83b8573a1d9d434f47 |
| 10 | L | SIRIUSX | 2370 | 759 | 5 | 0 | 2375 | mercury-2.5 | 6061 | 0394644ff0aaaf67534c5e71279ec5da347d20ccaa4a7e83b8573a1d9d434f47 |

G accounting repeatability: [G-accounting-variance.json](run/completion-verified/G-accounting-variance.json). Percentage spread = (max − min)/min × 100. Sample ranges are not confidence intervals. Prior nonstream B and F accounting evidence, preserved successes and previous failed reservations remain in [previous-report.md](run/completion-verified/previous-report.md). Economic accounting and cost-model reliability remain UNVERIFIED. No deployment or optimization was performed.

## Completion method and retained history

Both DIRECT and SiriusX calls used the same frozen-image Linux client, with identical request parameters. The previous Windows connection failure is retained and its cause is not claimed resolved. The earlier 30-second SiriusX timeout was not reproduced if this run passed; its historical cause remains UNKNOWN. No old checkpoint or reservation was reset. The original successful partner is retained in the previous report. This completion dispatched 9 calls, including 0 bounded transient retries. Each failed/unknown call retains its full reservation. Privacy/quality/parity failures are never retried. Production timeout, frozen runtime and optimization settings are unchanged.

[Every attempt and transport stage](run/completion-verified/attempts.json); [checkpoint](run/completion-verified/state.json); [retained previous report](run/completion-verified/previous-report.md).

## Accounting repeatability statistics

| Payload | Route | Samples | Min | Max | Median | Absolute spread | Spread / minimum % |
|---|---|---|---|---|---|---|---|
| B (retained) | DIRECT | 5 | 2265 | 2355 | 2312 | 90 | 3.973509933774834437086092715 |
| B (retained) | SIRIUSX | 4 | 2272 | 2331 | 2331.0 | 59 | 2.596830985915492957746478873 |
| G (stream) | DIRECT | 2 | 16 | 16 | 16.0 | 0 | 0 |
| G (stream) | SIRIUSX | 2 | 16 | 16 | 16.0 | 0 | 0 |
| K/L (separate prefixes) | DIRECT | 3 | 2305 | 2383 | 2357 | 78 | 3.383947939262472885032537961 |
| K/L (separate prefixes) | SIRIUSX | 3 | 2317 | 2370 | 2370 | 53 | 2.287440656020716443677168753 |

All four retained SiriusX B observations fall within the expanded five-sample DIRECT B range. Both SiriusX G observations equal the DIRECT G count. Observed ranges are samples, not confidence intervals; K/L have different prefixes and must not be interpreted as matched direct/proxy input-count parity. [Complete statistics](run/completion-verified/accounting-repeatability.json).
