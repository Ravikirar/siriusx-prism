# STAGING_REPORT_RC1

SIRIUSX CONTEXT OPTIMIZER 0.1.0-rc.1

FUNCTIONAL STAGING GATE: BLOCKED

ECONOMIC CALIBRATION: BLOCKED BY PROVIDER ACCOUNTING

| Measurement | Result |
|---|---|
| Streaming G root cause | UNKNOWN |
| Streaming functional parity | BLOCKED |
| Request body parity | UNRESOLVED |
| SSE parser status | External observer only; RC1 opaque byte relay unchanged |
| Cache trials status | UNFINISHED |
| Functional staging status | BLOCKED |
| Economic calibration status | BLOCKED BY PROVIDER ACCOUNTING / UNVERIFIED |
| Budget used | $0.03561760 estimated/reserved of $1 |
| Live attempts | 78/100 cumulative; 2 new |
| RC1 changed | NO |
| Optimization / deduplication / semantic compression | DISABLED |
| External bounded transient retries | 0; maximum one retry per step |

## Stream path and interpretation

This run stopped on SIRIUSX G with QUALITY_FAIL after 1221.800 ms. The failed attempt and full reservation remain in the shared ledger. The journal is STOPPED and refuses replay; no automatic retry or continuation occurred. The original gateway was restored separately after this run stopped.

The previous 30-second G timeout lacked path timestamps. A passing repeat cannot prove its cause. UNKNOWN means the historical timeout was not localized; no RC1 defect is established. Current functional checks and historical incident attribution are separate. Two successful identical G pairs are the minimal authorized repeatability check, not a latency guarantee. Only these G calls have an external 90-second total observation deadline. Cache calls retain the external 30-second deadline. RC1 ProviderHTTP timeout remains 30 seconds, with the original frozen policy and callback rules. The latest user instruction authorizes bounded external transient retries; the native gateway still never retries.

An external launcher surrounds the exact frozen image with HTTPX request/response/transport observers and ASGI receive/send observers. No shipped function, allowed callback type, provider endpoint, timeout, request data or authorization logic was replaced. Monotonic clocks are recorded independently on Linux client and Linux server processes; offsets/durations are computed only within each clock domain. HTTPX read chunks are transport segments, not TCP packet captures. Gateway forwarding timestamps measure completion of ASGI send, not physical network transmission. SSE parsing is solely in the external observer; production has no SSE parser. Observer CPU time is recorded.

| Order | Case | Route | HTTP | First provider/upstream byte ms | First client byte ms | TTFT ms | Completion ms | Quality | Error |
|---|---|---|---|---|---|---|---|---|---|
| 1 | G | DIRECT | 200 | 1050.978 | UNKNOWN | 1051.091 | 1053.859 | PASS | NONE |
| 2 | G | SIRIUSX | 200 | 1190.864 | 1215.760 | 1215.828 | 1221.800 | FAIL | QUALITY_FAIL |

All individual monotonic stage timestamps, stage durations, framing counts/sizes, partial buffer lengths, boundary/UTF-8 split flags, terminator status, prepared outbound synthetic-body digest/length and fixed non-secret headers are in [state.json](run/g-stream-investigation/state.json). A client digest describes prepared HTTPX request bytes; it does not prove successful transmission. A server outbound probe is available only if the SiriusX route actually runs. This records no prompt/output text, raw SSE, Authorization values, API keys, cookies or arbitrary exception strings.

## Functional gate

| Check | Evidence/result |
|---|---|
| Request parity | UNRESOLVED |
| Non-stream parity | PASS (retained prior successes) |
| Stream parity | BLOCKED: G investigation incomplete |
| Tools | PASS (retained tool-call and tool-result history checks) |
| Unicode | BLOCKED: G |
| Structured output | PASS (retained strict F nonstream and stream checks) |
| Failure handling | Offline timeout/cancellation/privacy regression evidence; failed live attempts reserved, never replayed |
| Cache functional behavior | UNFINISHED |

## Economic accounting remains separate

Identical G streaming bodies are compared only with G; cache prefixes K and L differ intentionally by trial/route labels and are not pooled. Counts are recorded unchanged. Cache hits demonstrate provider-reported reuse, not reconciled billing. No fixed token offset, normalized usage, optimizer savings or promotional-credit charge is claimed. Target-rate ledger estimates are not invoices. The dashboard retains its wider controlled/economic gate as NOT_PASSED and reports zero optimizer tokens avoided/savings.

| Order | Case | Route | Prompt | Cached | Completion | Reasoning | Total | Model | Body bytes | SHA-256 |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 | G | DIRECT | 16 | 0 | 11 | 0 | 27 | mercury-2.5 | 272 | 0729b700dfb5f2b86cd8fb09efa268e57fc22107fdbfbb022dad93f273cfe6f2 |
| 2 | G | SIRIUSX | 16 | 0 | 12 | 0 | 28 | mercury-2.5 | 272 | 0729b700dfb5f2b86cd8fb09efa268e57fc22107fdbfbb022dad93f273cfe6f2 |

G accounting repeatability: [G-accounting-variance.json](run/g-stream-investigation/G-accounting-variance.json). Percentage spread = (max − min)/min × 100. Sample ranges are not confidence intervals. Prior nonstream B and F accounting evidence, preserved successes and previous failed reservations remain in [previous-report.md](run/g-stream-investigation/previous-report.md). Economic accounting and cost-model reliability remain UNVERIFIED. No deployment or optimization was performed.

## Completion method and retained history

Both DIRECT and SiriusX calls used the same frozen-image Linux client, with identical request parameters. The previous Windows connection failure is retained and its cause is not claimed resolved. The earlier 30-second SiriusX timeout was not reproduced if this run passed; its historical cause remains UNKNOWN. No old checkpoint or reservation was reset. The original successful partner is retained in the previous report. This completion dispatched 2 calls, including 0 bounded transient retries. Each failed/unknown call retains its full reservation. Privacy/quality/parity failures are never retried. Production timeout, frozen runtime and optimization settings are unchanged.

[Every attempt and transport stage](run/completion-20260927/attempts.json); [checkpoint](run/completion-20260927/state.json); [retained previous report](run/completion-20260927/previous-report.md).
