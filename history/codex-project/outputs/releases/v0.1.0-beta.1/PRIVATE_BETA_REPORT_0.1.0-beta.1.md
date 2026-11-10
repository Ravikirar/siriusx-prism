# SiriusX Prism 0.1.0-beta.1 — private beta pre-flight

**PRIVATE BETA PRE-FLIGHT: READY**

**CONTROLLED PRIVATE BETA: BLOCKED** — live execution is not approved, the historical 145-attempt allocation is exhausted, and unknown cache accounting prevents positive economic eligibility for the calibrated 10–40% duplicate templates under the conservative beta policy. No live beta or 100-request batch has begun. No production-ready or public marketing claim is made.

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
