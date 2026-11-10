# STAGING_REPORT_RC1

SIRIUSX CONTEXT OPTIMIZER 0.1.0-rc.1

FUNCTIONAL STAGING GATE: BLOCKED

ECONOMIC CALIBRATION: BLOCKED BY PROVIDER ACCOUNTING

The requested G pair was attempted once per route. DIRECT failed with NETWORK_ERROR after 11,149.542 ms, without a recorded body-send completion, provider headers or stream bytes. Its full $0.0033728 reservation remains charged/reserved. The still-unsent SiriusX partner then passed in 1,266.826 ms. The DIRECT request was never repeated. No repeat pair or cache trial was sent because the pair did not pass.

| Measurement | Result |
|---|---|
| Streaming G root cause | UNKNOWN (classification H) |
| Failure boundary | DIRECT request start to transport/body-send completion; no send completion or provider response observed |
| Direct first-byte latency | NOT OBSERVED; zero stream chunks |
| SiriusX upstream first-byte latency | 1252.186 ms after server request receipt |
| SiriusX client first-byte latency | 1262.285 ms after client request start |
| SiriusX first content delta / TTFT | 1262.432 ms after client request start |
| Stream completion latency | 1266.826 ms client wall time |
| Upstream first byte to ASGI handoff | 0.320 ms |
| Request body parity | PASS: prepared DIRECT body = SiriusX ingress body = observed gateway outbound body; DIRECT transmission was not confirmed |
| SSE parser status | SiriusX upstream and client probes PASS; DIRECT had no data to parse; RC1 remains opaque byte relay |
| Cache trials status | UNFINISHED; 0 of 6 sent |
| Functional staging status | BLOCKED: DIRECT G failure prevents complete/repeated paired checks |
| Economic calibration status | BLOCKED BY PROVIDER ACCOUNTING / UNVERIFIED |
| Budget used | $0.03223335 estimated/reserved of $1; includes failed reservations |
| Live attempts | 76/100 cumulative; 2 new |
| RC1 changed | NO |
| Production upstream timeout | 30 seconds unchanged |
| G external observation deadline | 90 seconds only |
| Optimization / deduplication / semantic compression | DISABLED |
| Automatic retries | NONE |
| Deployment | NONE |

## Failure attribution

The latest DIRECT failure occurred before the transport reported completed request-body sending. No HTTP status, provider headers, first byte, SSE event or content delta was observed. The exact DNS/connect/TLS/write substage was not captured for that failed call, so a narrower root cause cannot be assigned. A later credential-free DNS/TCP/TLS check passed in 365.069 ms; it sent no HTTP request, used no key and consumed no provider attempt. That later result does not explain the earlier connection failure.

The original 30-second SiriusX G timeout was not reproduced by its single current partner. Prompt upstream arrival and a 0.320445 ms upstream-to-ASGI handoff show no current gateway buffering/forwarding delay in this sample. One successful partner cannot establish repeatability. No RC1 defect has been proven. Classification is exactly H: UNKNOWN; the current DIRECT connection failure and historical SiriusX timeout remain distinct unresolved events.

## Monotonic stream path

Each probe stores absolute monotonic timestamps and offsets relative to its own start, plus stage-to-stage durations. Windows client and Linux server clocks are never subtracted from one another. Gateway send timestamps measure ASGI handoff completion, not physical network transmission. HTTPX segments are not TCP packet captures.

| Stage | DIRECT client offset ms | SiriusX client offset ms | SiriusX server offset ms |
|---|---|---|---|
| Request start/receipt | 0.000 | 0.000 | 0.000 |
| Request body received by gateway | NOT OBSERVED | NOT OBSERVED | 42.711 |
| Provider request construction | NOT OBSERVED | NOT OBSERVED | 208.398 |
| Request body send completed | NOT OBSERVED | 7.409 | 437.347 |
| Response headers received | NOT OBSERVED | 1181.112 | 1168.901 |
| First provider/upstream/client byte | NOT OBSERVED | 1262.285 | 1252.186 |
| First complete SSE event | NOT OBSERVED | 1262.380 | 1252.250 |
| First content delta | NOT OBSERVED | 1262.432 | 1252.290 |
| First ASGI client handoff | NOT OBSERVED | NOT OBSERVED | 1252.506 |
| Final SSE event / DONE | NOT OBSERVED | 1263.210 | 1253.565 |
| Final ASGI client handoff | NOT OBSERVED | NOT OBSERVED | 1256.808 |
| Stream completed | NOT OBSERVED | 1266.808 | 1256.809 |
| Timeout/error observation | 11149.552 | NOT OBSERVED | NOT OBSERVED |

Server stage durations: body send to headers = 731.554 ms; headers to first byte = 83.285 ms; first byte to first SSE event = 0.064 ms; first SSE event to content = 0.040 ms; content to final event = 1.275 ms; final event to completion = 3.244 ms; upstream byte to ASGI client handoff = 0.320 ms; upstream final to ASGI client final = 3.243 ms.

## Request and framing parity

All three prepared/observed bodies match SHA-256 `0729b700dfb5f2b86cd8fb09efa268e57fc22107fdbfbb022dad93f273cfe6f2`, 272 bytes. Model is `mercury-2.5`; stream=true; tools and response_format are absent. The provider endpoint is the fixed Inception /v1/chat/completions endpoint. Non-secret headers match: content-type=application/json, accept=text/event-stream, accept-encoding=identity. The hash applies only to the exact public synthetic G payload, not customer content. It proves body equality at the observer boundaries, not successful DIRECT TLS transmission.

- DIRECT client: 0 chunks; sizes=[]; total=0 bytes; complete SSE events=0; partial buffer lengths=[]; event spans chunks=False; UTF-8 spans chunks=False; DONE=False; parser=INCOMPLETE; observer thread CPU=0.000000 ms.
- SiriusX upstream: 3 chunks; sizes=[629, 596, 14]; total=1239 bytes; complete SSE events=5; partial buffer lengths=[0, 0, 0]; event spans chunks=False; UTF-8 spans chunks=False; DONE=True; parser=NONE; observer thread CPU=0.328651 ms.
- SiriusX client: 3 chunks; sizes=[629, 596, 14]; total=1239 bytes; complete SSE events=5; partial buffer lengths=[0, 0, 0]; event spans chunks=False; UTF-8 spans chunks=False; DONE=True; parser=NONE; observer thread CPU=0.000000 ms.

Upstream/client segment sizes, total bytes, SSE counts and terminator agree. The expected Unicode reply passed the in-memory deterministic quality check; reply text was discarded. Live G did not split UTF-8 or SSE events across segments in this sample. Offline checks cover all byte boundaries and randomized fragmentation; native-image proof preserved byte-for-byte segments with single-byte UTF-8 splits. Diagnostic parsing is outside production; RC1 has no SSE parser.

## Functional gate

| Check | Result |
|---|---|
| Request parity | PASS at observed body boundaries; DIRECT transmission unconfirmed |
| Non-stream parity | PASS: retained earlier corpus successes |
| Stream parity | BLOCKED: DIRECT G connection failure; SiriusX partner PASS; paired repeats not run |
| Tools | PASS: retained forced tool and tool-result history checks |
| Unicode | SiriusX G PASS; DIRECT G repeatability unresolved |
| Structured output | PASS: retained F nonstream and stream checks |
| Failure handling | PASS in offline regressions: privacy stop, forbidden route, 30-second timeout semantics, cancellation, no retry and pessimistic ledger retention |
| Cache functional behavior | UNFINISHED: all six trials remain pending |

## Economic calibration

| Measurement | Result |
|---|---|
| Token accounting repeatability | UNVERIFIED: original identical DIRECT B counts 2312, 2355, 2302; no offset or normalization |
| Cache accounting | UNVERIFIED: six cache trials not run; current SiriusX G reports zero cached tokens |
| Cost-model reliability | UNVERIFIED: configured rate estimates/reservations are not reconciled billing or promotional-credit deductions |

| Route | HTTP | Prompt | Cached | Completion | Reasoning | Total | Returned model | Quality | Error |
|---|---|---|---|---|---|---|---|---|---|
| DIRECT | UNKNOWN | UNKNOWN | UNKNOWN | UNKNOWN | UNKNOWN | UNKNOWN | UNKNOWN | UNKNOWN | NETWORK_ERROR |
| SIRIUSX | 200 | 16 | 0 | 12 | 0 | 28 | mercury-2.5 | PASS | NONE |

Counts are preserved as returned. Cache and reasoning tokens are subsets, not added twice. No token savings, normalized usage, fixed accounting offset or optimizer economic benefit is claimed. Dashboard optimizer input tokens avoided and attributable savings remain zero; its wider controlled/economic gate remains NOT_PASSED. Previous B/F min/max/median/spread and range-overlap evidence is preserved in [previous-report.md](run/g-stream-investigation/previous-report.md). This incomplete G pair cannot establish a new direct/proxy usage variance range.

## Verification and restoration

All 98 external staging tests passed, including the one-call partner/no-replay regression; Ruff passed. In the exact frozen image, 6 baseline and 9 observer checks passed with network disabled: G and both cache templates preserve all byte segments, provider timeout behavior, privacy stops and forbidden-route stops. Execution timeout stayed 750 ms; ProviderHTTP timeout stayed 30 seconds; sealed callback methods were not replaced. Image, complete environment, user, resources, ports and security settings match the original container. The observer changes only the external launcher and adds a read-only mount.

The temporary observer was stopped and the original unchanged RC1 gateway was restored. Restoration is confirmed by [final-verification.json](run/g-stream-investigation/final-verification.json). Frozen 99-file SHA inventories for both source and release passed. Existing RC1 full-suite release evidence remains historical; only the external staging suite was rerun during this investigation. No optimization, deployment, production-timeout change or RC1 patch occurred.

Artifacts retain metadata only: [DIRECT journal](run/g-stream-investigation/state.json), [SiriusX partner journal](run/g-stream-investigation/partner-state.json), [configuration equality](run/g-stream-investigation/configuration-proof.json), [credential-free connectivity](run/g-stream-investigation/connectivity-only.json), [conclusions](run/g-stream-investigation/conclusions.json). Journals refuse failed or uncertain replay. Keys existed only in the hidden prompt and active request memory; no prompts, outputs, raw SSE, API keys, Authorization values, cookies or arbitrary exceptions were written.
