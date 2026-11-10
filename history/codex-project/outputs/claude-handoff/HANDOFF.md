# Tranche 1 checkpoint — STOPPED

SiriusX Prism 0.1.0-beta.1 operational tranche PASSED in its observed scope: 20 attempts, 13 NO_OP completions, 6 safe token-cap refusals and 1 hourly-cap refusal; 47 provider operations; $0.09653950 new reservations and $0.30568923 lifetime reservations. No retries. Cache and latency economics block optimization: zero optimized; median overhead 1.684 s / P95 2.383 s exceeds 500 ms. Gross saving $0; modelled net -$0.048420993 on 13 completed requests, plus $0.008 blocked count reservations. Never call the full optimization beta PASSED or production-ready. Requests 26–100 are not approved. Live flags OFF, shutdown ON, run client revoked, runner stopped. RC1 and beta source/config unchanged. Main report `outputs/PRIVATE_BETA_REPORT_0.1.0-beta.1.md`; metadata/evidence `outputs/siriusx-beta-tranche1/`. Independent reconciliation 463 checks passed. No new provider calls during verification.

## Earlier checkpoints (retained)

# Stage 7 checkpoint — 0.1.0-beta.1 private pre-flight

PRIVATE BETA PRE-FLIGHT: READY. No live provider calls; explicit user approval is required before the 100-request beta. Current synthetic-only economic acceptance is blocked by unknown cache accounting; do not weaken the conservative cache gate or claim live beta passed.

Source: `outputs/siriusx-beta/`. Image: `sha256:c6624ffa6eab3654a6ae6ec65644a2dd25a300640a6b418f23e2c52fa0b9121e`. Frozen RC1 remains unchanged. Report: `outputs/PRIVATE_BETA_REPORT_0.1.0-beta.1.md`. Release/evidence: `outputs/releases/v0.1.0-beta.1/`. Final distinct coverage: 1,571 Python + 21 frontend tests passed; final 95 beta tests also passed in the unprivileged, network-disabled Linux image. Historical ledger remains 145 attempts / $0.20914973 under $1; no new attempt allocation is approved. Initial allowlist accepts only the nine public synthetic templates, not raw customer content. Operator defaults and hidden-key/auth/rollback/shutdown commands are in `outputs/siriusx-beta/README.beta.md`.

## Earlier checkpoints (retained)

# SiriusX Context Optimizer — handoff to Claude

## Current Gemini checkpoint — deterministic economic proof complete

The nine-case Gemini DEDUPLICATE study completed 2026-09-27. All nine DIRECT/SiriusX pairs passed native countTokens/input accounting, structured-output quality, numeric/negation/constraint checks, source and unique-evidence preservation, tool-chain/schema integrity and unchanged system prefixes. All 36 HTTP calls returned 200 with zero retries. Only the external synthetic adapter invoked the real frozen planner and DEDUPLICATE executor; frozen RC1 and its normal NO_OP gateway remain unchanged. Semantic compression, model routing and public deployment remain disabled.

Best representative: LARGE_40, 68,249 → 41,049 native input tokens; 27,200 removed (39.8541%). Provider gross saving: $0.00680000 (39.6831%) verified from measured native usage at configured uncached input/output prices. This is not a reconciled bill or proof of cache misses. Modelled execution cost: $0.00000910; modelled net at the explicit $0/added-second sensitivity: $0.00679090. The four latency valuations are sensitivity scenarios, not measured customer values. Cache economics and account billing remain UNVERIFIED.

Shared ledger: 145 of 145 attempts / $0.20914973 estimated or reserved within the $1 cap. This study adds 36 attempts to the preserved 109-attempt parent checkpoint. All 18 countTokens reservations remain retained pending billing evidence. No live attempts remain under the current limit; do not replay or reset journals. Read outputs/STAGING_BUDGET_LEDGER.json rather than using an older parent snapshot as the total.

All 214 external Windows tests passed (new study 33, Gemini calibration 44, OpenAI 31, Inception 106), all 33 new study tests passed in network-disabled frozen Linux, and all 69 final checks passed. The earlier 1,476 passing frozen application tests are retained with unchanged verified source; they were not represented as rerun for this external study. Inception remains separately functional PASSED / economic BLOCKED BY PROVIDER ACCOUNTING. No credential, raw prompt or raw response is retained in study metadata.

Read `outputs/staging-gemini-dedup-rc1/ECONOMIC_PROOF_REPORT.md`, its `run/final-verification.json`, `outputs/STAGING_BUDGET_LEDGER.json` and `outputs/ECONOMIC_CALIBRATION_REPORT.md`. No credential is included. The new user-authorized study supersedes the older cache/overhead blocking rule for measured gross savings at configured rates; native cache and actual-billing economics remain separate and UNVERIFIED. Earlier sections are historical; do not replay them.

## Latest update — second-provider preparation, 2026-09-27

The user accepted preparing a separate accounting-first provider profile, then confirmed no OpenAI API key is available. The external `outputs/staging-openai-economics-rc1` profile and synthetic adapter pass **31 offline tests on Windows and the frozen Linux image**. No new provider calls were sent; the budget is still 87 attempts / $0.03835523. Read `outputs/ECONOMIC_CALIBRATION_REPORT.md` and the new profile README for current status. Second-provider live calibration and any measured net-saving proof remain pending. Preserve completed Inception evidence and frozen RC1; do not replay its journals or assume access to another account. Historical instructions below remain useful for evidence retrieval, not as an instruction to resume Inception.

## Final update — investigation completed 2026-09-27

This update supersedes the historical pending-work status below. Two G Unicode streaming pairs and all six cache trials passed. The last continuation sent nine calls, retained one successful DIRECT observation, and used zero retries. Ledger: **87 attempts, $0.03835523 estimated/charged/reserved**, within the existing $1 cap. **FUNCTIONAL STAGING: PASSED. ECONOMIC CALIBRATION: BLOCKED BY PROVIDER ACCOUNTING.** All 106 staging tests pass on Windows and Linux; all 1,476 application tests are verified (1,475 passed in the restricted run, and the CIM inspection test passed with host inspection access). Frozen RC1 remains unchanged, the normal gateway is restored, and optimization remains disabled.

Current evidence is in `outputs/staging-inception-rc1/STAGING_REPORT_RC1.md`, `run/completion-verified/state.json`, `accounting-repeatability.json`, and `final-verification.json`. Earlier quality/network/timeout failures and their full reservations remain retained; their cause is not invented. No calls remain scheduled. Do not replay completed or stopped journals. Economic accounting requires reliable provider usage/billing evidence rather than more assumed token offsets.

Prepared 2026-09-27 from the saved local artifacts. This is a transfer of context, not authorization to deploy, change frozen RC1, reset a checkpoint, or automatically retry a failed provider request. The original latest investigation request is copied verbatim into `LATEST_USER_REQUEST.txt`. No API key or raw response is included.

## Open the existing workspace

Windows workspace:

```text
C:\Users\Admin\Documents\Codex\2026-09-26\https-chatgpt-com-share-6ab730e7-0e6c
```

Use Claude Code locally in that folder so it can read the implementation, tests, reports and persisted progress. This workspace is not a Git checkout. Do not infer a Git history or create a new project in place of it. No automatic import of the Codex conversation is available through these files; this handoff summarizes the relevant history and points to the actual evidence. The original task text supplies its exact requirements.

Claude was not found on the current PowerShell PATH during handoff preparation. Official setup/quickstart: https://code.claude.com/docs/en/quickstart. Install/sign in separately if needed; the Inception key is not an Anthropic credential.

After Claude Code is installed, from PowerShell:

```powershell
Set-Location -LiteralPath 'C:\Users\Admin\Documents\Codex\2026-09-26\https-chatgpt-com-share-6ab730e7-0e6c'
claude
```

Paste `START_PROMPT.txt` into Claude. The workspace-root `CLAUDE.md` points here automatically. Using the current local workspace avoids copying virtual environments, Docker images and local progress to another machine.

## Current status — read this before any live call

| Item | Saved result |
|---|---|
| Version | SiriusX Context Optimizer 0.1.0-rc.1 |
| Active scope | Inception staging investigation only |
| Functional staging gate | BLOCKED |
| Economic calibration | BLOCKED BY PROVIDER ACCOUNTING / UNVERIFIED |
| External staging tests | 98 passed, 0 failed |
| Latest offline frozen-image proof | 6 baseline checks and 9 observer checks passed; network disabled |
| Frozen SHA verification | 99-file inventory passed for both source and release |
| Cumulative attempts | 76 of 100 |
| Charged/reserved estimate | $0.03223335 of $1 |
| Maximum per-request amount | $0.02 |
| Latest new live calls | One DIRECT G, one SIRIUSX G; no replay, repeat pair or cache trial |
| DIRECT G | NETWORK_ERROR after 11,149.542 ms; no body-send completion, headers or bytes observed |
| SIRIUSX G | HTTP 200, quality PASS, Unicode PASS, completed in 1,266.826 ms |
| G failure classification | H: UNKNOWN; no proven RC1 defect |
| Cache trials | All six unfinished |
| Gateway | Original unchanged RC1 container restored and ready at last verification |
| Temporary observer | Stopped; `/__staging_trace` removed from the normal gateway |
| Optimization/deduplication/semantic compression | Disabled |
| Automatic retries/deployment | None |

The DIRECT failed call keeps its full $0.0033728 reservation. The successful SiriusX partner added a configured-rate $0.00001220 estimate. These amounts are not invoices or verified promotional-credit deductions. Do not reset, refund or reinterpret an unknown reservation merely because a call failed.

The single SiriusX partner does not clear G repeatability: its matching DIRECT request failed. Do not claim the historical 30-second SiriusX timeout is explained by the newer DIRECT network error. The events are distinct.

## Read these files first

All paths below are relative to the workspace unless noted.

1. `outputs/claude-handoff/LATEST_USER_REQUEST.txt`: exact current mission and final gate wording.
2. `outputs/staging-inception-rc1/STAGING_REPORT_RC1.md`: latest report with every measured stream stage and the uncertainty.
3. `outputs/staging-inception-rc1/run/spend-ledger.json`: authoritative shared cumulative ledger.
4. `outputs/staging-inception-rc1/run/g-stream-investigation/conclusions.json`: latest merged conclusion.
5. `outputs/staging-inception-rc1/run/g-stream-investigation/state.json`: stopped DIRECT G journal; one observation.
6. `outputs/staging-inception-rc1/run/g-stream-investigation/partner-state.json`: successful, single-use SiriusX partner; one observation.
7. `outputs/staging-inception-rc1/run/g-stream-investigation/final-verification.json`: final tests, frozen hashes, gateway restoration and privacy scans.
8. `outputs/staging-inception-rc1/run/g-stream-investigation/configuration-proof.json`: original/observer container settings matched.
9. `outputs/staging-inception-rc1/run/g-stream-investigation/connectivity-only.json`: credential-free DNS/TCP/TLS succeeded after the DIRECT failure; zero HTTP/API requests.
10. `outputs/staging-inception-rc1/run/g-stream-investigation/previous-report.md`: preserved older evidence, accounting spread and earlier streaming progress.
11. `outputs/staging-inception-rc1/README.md`: current status followed by historical launcher notes.
12. `outputs/staging-inception-rc1/INCEPTION_USAGE_FINDING.md`: earlier six-call same-body accounting diagnostic and an unsent support question. Its older budget count is historical.

Older top-level verification/preparation files describe earlier checkpoints. Prefer the latest `run/g-stream-investigation/` results and the shared ledger for current counts. Preserve all earlier journals and reservations.

## Workspace map

| Path | Role | Editing scope |
|---|---|---|
| `outputs/siriusx/` | Complete existing application, dashboard, tests, audit/security docs, build/verification scripts | Frozen RC1: inspect only |
| `outputs/releases/v0.1.0-rc.1/` | Frozen release artifacts and `RELEASE_IDENTITY.json` SHA inventory | Inspect only |
| `outputs/staging-inception-rc1/` | External Inception profile, diagnostic harnesses, tests and reports | Investigation work belongs here |
| `outputs/staging-inception-rc1/run/` | Metadata journals, usage evidence, shared ledger | Preserve; no resetting failed/uncertain intents |
| `outputs/staging-rc1/` | Original OpenAI staging profile, inherited budget evidence | Preserve; its snapshot must not change |
| `work/` | Existing runtimes and scratch/proof scripts | Scratch only; not frozen application |

Frozen image config digest:

```text
sha256:08ec96dae5e18e03722d23f4df570f79f4055f3d3f701bafb38802700fb2a0fe
```

`staging.verify_release()` checks source and release inventories against the identity. Do not rebuild/tag a different image and describe it as this release.

## Relevant external code

Under `outputs/staging-inception-rc1/`:

- `staging.py`: config validation, closed Receipt schema, pessimistic spending reservations/settlement, inherited budget, release verification and original runner. Only active strategy is NO_OP.
- `corpus.py`: public synthetic A–J cases. G is the Unicode reply case; F is strict JSON; E/E2 exercise tools/history. K/L use repeated static prefixes.
- `checkpoint_investigation.py`: metadata-only observations, body equality, external total deadlines, atomic checkpoints, spreads and guarded continuation. F-only timeout90 was outside RC1.
- `authorized_network_runner.py`: separate historical permitted-network continuation. It is STOPPED and must not replay.
- `stream_trace.py`: bounded byte/SSE/UTF-8 framing probes, closed metadata validators, canonical G/cache allowlist and monotonic timings. Response text is only in active-call memory for quality checks.
- `observer_gateway.py`: temporary external HTTPX/ASGI observers around the unchanged native application. No shipped ProviderHTTP method, sealed callback registration, timeout or policy is patched. Produces metadata at a temporary loopback trace endpoint.
- `compose.yaml`: normal frozen Inception gateway configuration.
- `compose-g-observer.yaml`: same image/environment/security/limits, external observer command and additional read-only profile mount; same port8183.
- `keep-g-observer-alive.py`: stops the normal container temporarily, starts observer, waits, then restores the original container. Keeps a WSL client alive so Docker does not disappear when the last client exits.
- `g_stream_investigation.py`: prepared two G pairs then six cache calls, with cache gated on both G pairs passing. Stopped after DIRECT failed; never reset it.
- `g_stream_partner.py`: sent the previously unsent SiriusX half once. Existing partner intent refuses replay.
- `dashboard.py`, `run/metrics.json`: separate metadata-only local dashboard. Optimizer savings/tokens avoided remain zero; wider controlled/economic gate remains NOT_PASSED.
- `tests/test_stream_trace.py`: framing, all byte boundaries, random splits, metadata rejection, timeout, no-replay, ten-call plan and single unsent-partner regressions.
- Other `tests/test_*.py`: original profile, checkpoint, pricing/usage and privacy regressions.

Relevant scratch scripts under `work/`:

- `g-observer-wire-proof.py`: exact frozen-image offline baseline/observer equivalence, fragmented bytes, privacy/route stops and timeout behavior.
- `g-observer-config-proof.py`: compares complete environments and container security/resource settings in memory; writes only equality metadata.
- `inception-connectivity-only.py`: one DNS/TCP/TLS observation, no HTTP request/key/retry.
- `finalize-g-investigation.py`: merges stopped DIRECT journal and successful partner into the latest report/conclusions/dashboard metadata. It is tied to this recorded run; review assumptions before reuse.
- `verify-g-restoration.py`: verifies restored original gateway, frozen inventories, stopped observer, metadata privacy and current ledger; contains run-specific 76-attempt assertions.
- `inception-wire-check.py`: earlier 22 mocked frozen gateway request-byte checks.

Do not run every historical `.cmd` launcher. The older checkpoints are stopped and intentionally refuse replays. Creating a separate, explicitly authorized manual continuation is different from making the old journal READY.

## Runtime and offline commands

PowerShell commands, run from the workspace root. They make no real provider calls:

```powershell
.\work\rc1-final-wheel\Scripts\python.exe -B -m unittest discover -s outputs\staging-inception-rc1\tests -q
```

Expected last result: 98 tests passed. This is the external staging suite. Full application test/release evidence lives in the frozen release artifacts; it was not rerun in the last G-only investigation.

Frozen verification:

```powershell
.\work\rc1-final-wheel\Scripts\python.exe -B -c "import sys; sys.path.insert(0,'outputs/staging-inception-rc1'); import staging as s; s.verify_release(); print('FROZEN_INVENTORIES_PASSED')"
```

Latest changed-file lint command:

```powershell
.\work\windows-gate-20260926\.venv\Scripts\python.exe -m ruff check outputs\staging-inception-rc1\stream_trace.py outputs\staging-inception-rc1\observer_gateway.py outputs\staging-inception-rc1\g_stream_investigation.py outputs\staging-inception-rc1\g_stream_partner.py outputs\staging-inception-rc1\tests\test_stream_trace.py
```

Normal service readiness/version (local, credential-free):

```powershell
Invoke-RestMethod 'http://127.0.0.1:8183/health/ready'
Invoke-RestMethod 'http://127.0.0.1:8183/version'
wsl -u root -- docker ps
```

Normal local services can be started with `outputs/staging-inception-rc1/start-services.ps1`. Inspect first: no need to restart a ready service. Docker lives in WSL, not a Windows daemon. Some unused scratch/cache directories have ACL restrictions; skip unrelated caches rather than changing global permissions. The native installed-wheel interpreter above is already present.

Services last observed:

- Inception gateway `http://127.0.0.1:8183/health/ready`.
- Metadata dashboard `http://127.0.0.1:8184/`.
- Original container `siriusx-inception-staging-rc1-gateway-1`.
- Temporary observer container `siriusx-inception-g-observer-gateway-1`, stopped.
- A separate original OpenAI staging container on other ports is not part of this mission.

All containers use fixed existing images; do not pull or publish. The normal gateway's settings include UID10001, read-only root, dropped capabilities, no privilege escalation, logging none, 512MiB, one CPU, PID64, warm pool2, queue1, execution timeout750ms, ProviderHTTP timeout30, telemetry/dashboard flags false and all lossy strategy flags false.

## Latest G evidence and limits

Prepared DIRECT body, SiriusX ingress body and observed gateway outbound body matched:

```text
SHA-256 0729b700dfb5f2b86cd8fb09efa268e57fc22107fdbfbb022dad93f273cfe6f2
272 bytes; mercury-2.5; stream=true; no tools; no response_format
```

Headers matched: content-type application/json; accept text/event-stream; accept-encoding identity. The DIRECT connection failed before a send-completion marker, so its prepared hash is not proof of successful transmission.

SiriusX server times relative to server receipt: provider body sent437.347ms, headers1168.901ms, first upstream byte1252.186ms, first complete SSE event1252.250ms, first content delta1252.290ms, first ASGI client handoff1252.506ms, final upstream event1253.565ms, server completion1256.809ms.

Client times relative to its own start: first byte1262.285ms, first content1262.432ms, final client SSE event1263.210ms, completion1266.808ms, wall1266.826ms. Do not subtract Windows and Linux monotonic clocks from one another.

Upstream/client framing agreed: three HTTPX read segments of 629,596,14 bytes, total1239; five complete SSE events; zero residual partial lengths; DONE observed; parser NONE/PASS. No live split UTF-8 in this sample. Offline tests/proof cover fragmented UTF-8 and SSE. Server observer thread CPU was0.328651ms; this is a diagnostic overhead measurement, not application performance certification.

Usage: prompt16, cached0, completion12, reasoning0, total28, returned modelmercury-2.5. No normalization was applied.

RC1 streaming is an opaque byte relay. Production does not have an SSE parser. External observer parsing should never be mistaken for production parsing. HTTPX segments are not raw TCP packets; ASGI send completion is not a physical transmission timestamp.

## Prior evidence you must retain

Nonstream corpus parity and F strict JSON passed previously. Tool calls, tool-result history, numbers, code and Unicode checks passed. Stream A/E/F pairs passed, plus earlier DIRECT G; the subsequent historical SiriusX G hit a 30-second external timeout with HTTP200 but no validated usage. The latest partner did not reproduce that failure. Its original cause remains UNKNOWN.

An earlier external parser bug handled nullable optional tool fields incorrectly. That was repaired only in the staging harness; paid responses were discarded, so it was a plausible explanation for the old STREAM_INVALID event, not a proven diagnosis of its raw response.

An earlier failed dispatch in the default Codex sandbox had NETWORK_ERROR before HTTP. An unauthenticated TLS observation failed with PermissionError in that sandbox and passed with permitted network execution. Latest DIRECT G also failed despite permitted execution; a later credential-free TLS check passed. Do not assume every NETWORK_ERROR has the same cause. Do not disable TLS verification, silently enable redirects/proxies, or treat a failed connection as proof of a gateway bug.

Identical nonstream B DIRECT request bodies reported prompt counts2312,2355,2302: min2302/max2355/median2312/absolute spread53/percentage spread2.3023458% of minimum. Original SiriusX B counts2331,2272,2331: min2272/max2331/median2331/spread59/2.5968310%; one lay outside the original direct sample range. Expanded earlier B direct sample range2265–2355 contained four SiriusX observations. Sample ranges are not confidence intervals or a proven offset. F accounting did not share all B properties. Never pool different cases, stream modes or trial prefixes.

Earlier checkpoint roots under `run/`: `checkpoint-investigation/` STOPPED on DIRECT A STREAM_INVALID; `checkpoint-stream-continuation/` STOPPED on DIRECT A NETWORK_ERROR; `checkpoint-network-permitted/` STOPPED on SIRIUSX G TIMEOUT. Keep these intact. OpenAI's prior-budget snapshot is inherited and checked against its unchanged ledger.

## Constraints that remain binding

- Modify only external staging diagnostics/reporting. Frozen RC1 application, dependencies, release identity and image remain unchanged. Proven runtime defects require a report first; actual fixes belong in separately versioned RC2.
- No optimization, deduplication, semantic compression, pruning, model routing or invented native compaction. Default native pipeline remains NO_OP.
- No automatic retries, uncertain replay, whole-corpus rerun, budget reset, production-deadline increase or deployment.
- G may use a90-second external total observation window. RC1 ProviderHTTP stays30 seconds and execution policy750ms. Cache trials keep the existing external30-second limit.
- Keep $1/100-attempt cap, $.02 per request, one request at a time, ten-second minimum interval, maxcompletion128, maxinputcap16384 and maxrequest12000bytes.
- Read and pessimistically reserve the shared ledger before each dispatch; fsync intent before dispatch; keep full unknown reservations. Do not overwrite inherited OpenAI spending.
- Keys remain in a hidden local prompt and active request memory. Never put provider credentials into conversation, shell arguments, environment, files, normal telemetry, logs or exception strings. The prior key was exposed in chat; use a replacement staging key. No credential was transferred here.
- Only metadata may persist: bounded numeric timing/framing/usage fields and fixed safe labels. No prompts/outputs/raw SSE/customer fingerprints/cookies/headers containing secrets. Body hashing is restricted to these exact public synthetic requests.
- Quality FAIL cannot forward optimized content. RAW fallback requires original privacy-allowed route. Privacy BLOCKED or forbidden route means STOP. Optimizer/evaluator errors cannot bypass those frozen rules.
- Do not interpret variable provider token counts as optimizer savings. Include cache, compressor, latency and quality economics when applicable; all optimizer economics remain disabled here.
- Functional and economic gates are independent. Even complete functional parity does not establish verified billing/credit semantics or production readiness.

## Remaining work and completion criteria

1. Verify the actual files and run the offline tests/release inventory checks. No permission question is needed for these read-only/offline steps.
2. Review connectivity and harness transport-stage instrumentation. The failed DIRECT call's DNS/connect/TLS/write substage was not recorded. Add bounded metadata stages externally if useful, then test offline.
3. Prepare a separate manual continuation for G, preserving both old journals, the successful partner and its costs. A new DIRECT attempt would repeat a failed call: get explicit manual-continuation authorization instead of resetting a journal or adding an automatic retry loop. Any repeated successful G calls must be the minimal repeatability measurement authorized by the user's task.
4. Once identical DIRECT/SiriusX G pairs pass and the requested minimal repeatability check passes, mark STREAMING FUNCTIONAL PARITY PASSED. Do not yet mark full functional staging passed.
5. Only then run six unfinished cache trials: three identical static-prefix requests per route, K DIRECT/L SIRIUSX. Reuse the defined corpus and record order, usage/cache/TTFT/latency/status/model. Never alter a stable prefix within a route's repetitions. Review `case_for()` and the existing checkpoint trial identifier.
6. Update STAGING_REPORT_RC1.md with functional request/nonstream/stream/tools/Unicode/structured/failure/cache results separately from accounting/cache/cost-model reliability. Preserve raw usage values; calculate same-payload spreads honestly, never fixed offsets.
7. Restore the normal gateway after observers; verify its fixed image, configuration, readiness/version, frozen hashes, no credential/raw-data files and unchanged optimization settings.

If all functional checks pass while usage remains unreliable, the requested output is:

```text
SIRIUSX CONTEXT OPTIMIZER 0.1.0-rc.1
FUNCTIONAL STAGING GATE: PASSED
ECONOMIC CALIBRATION: BLOCKED BY PROVIDER ACCOUNTING
```

If G remains unresolved, report FUNCTIONAL STAGING GATE BLOCKED and only the failure location supported by captured evidence. If an RC1 defect is proven, stop live investigation and write minimal reproduction/component/root cause/proposed RC2 fix/required regression tests. Do not silently patch RC1.

## Transfer references

Official Claude Code quickstart: https://code.claude.com/docs/en/quickstart — install/start in a project directory and read local files as needed.

Official project memory documentation: https://code.claude.com/docs/en/memory — project-level CLAUDE.md instructions.

No external service was contacted with project files or credentials during handoff preparation. Starting Claude Code and permitting it to read files will make selected content available to that service; the credential-free handoff is not a complete verbatim chat export.
