# Inception controlled staging — immutable RC1

Selected provider: Inception Labs. Selected model: `mercury-2.5`. Sole upstream endpoint: `https://api.inceptionlabs.ai/v1/chat/completions`. This is a separate external staging profile; the original OpenAI profile and frozen application/release artifacts are preserved. No RC1 source was changed or image rebuilt.

## Final investigation status

**FUNCTIONAL STAGING: PASSED. ECONOMIC CALIBRATION: BLOCKED BY PROVIDER ACCOUNTING.** The two Unicode streaming pairs and all six cache trials completed successfully. The final continuation sent nine calls without retries and retained one earlier successful DIRECT observation. The cumulative ledger is **87 attempts and $0.03835523 estimated/reserved**. All **106 external staging tests pass on Windows and Linux**. The original gateway is restored, its timeout remains 30 seconds, and frozen RC1 is unchanged. Optimization stays disabled. The metadata dashboard shows functional and economic status separately. See [STAGING_REPORT_RC1.md](STAGING_REPORT_RC1.md) and [completion checkpoint](run/completion-verified/state.json). No further calls are scheduled; completed and stopped journals are never replayed.

## Launcher history

**Historical result:** the F pair passed in 1.28 seconds DIRECT / 1.10 seconds SIRIUSX, with identical 438-byte bodies and SHA-256 values. The remaining nonstream cases passed. That run stopped on DIRECT streaming A with `STREAM_INVALID`, before its SiriusX pair, at **65 attempts and $0.02176905 estimated/reserved**. Nonstream parity passed; economics remained unverified.

An offline regression reproduced an external-parser bug handling optional nullable tool fields. That parser has been corrected and all **78 staging tests pass**. The discarded live response was not retained, so the exact live cause is still unconfirmed. Frozen RC1 is unchanged. The old failed receipt, stopped state and full unknown reservation remain intact under `run/checkpoint-investigation/`.

After explicit manual authorization, **Run remaining streams manually.cmd** uses the separate prepared checkpoint at `run/checkpoint-stream-continuation/`. It attempts DIRECT streaming A once, then its paired SiriusX call and remaining stream/cache cases if successful: **14 calls maximum, $0.0472192 maximum new reservation**, within the same 100-attempt/$1 cap. Maximum cumulative attempts would be 79. No successful F or nonstream call is repeated. These calls all retain 30-second observation limits. It does not automatically restart or retry after failure; a fresh hidden local key entry is required. This continuation was prepared without paid calls during parser repair and opened after explicit user authorization.

**Completed F investigation plan:** **Run F checkpoint investigation.cmd** retained the latest 14 successful calls. At preparation, the ledger had 55 attempts and $0.01788165 estimated/reserved, including the original DIRECT F timeout and later manual runs. The explicitly authorized F pair runs first (one DIRECT, one SIRIUSX), with identical serialized synthetic bodies and non-secret parameters. If both pass, the 21 unfinished observations follow; successful calls are not replayed. At most 23 new attempts are admitted, reserving at most $0.0775744. The resulting maximum cumulative count is 78/100.

Only that nonstream F pair has a **90-second external wall-clock deadline**, implemented with cancellation across the whole exchange, including trickled response bytes. All other new calls retain the external 30-second deadline. Frozen RC1's upstream 30-second timeout is unchanged and may stop a gateway request earlier. A failed/uncertain dispatch is journaled and blocks automatic continuation or retry. A fresh hidden local key prompt is required.

`run/checkpoint-investigation/state.json` retains closed observation metadata and progress. `conclusions.json` and `STAGING_REPORT_RC1.md` report functional parity separately from economic accounting. A complete functional run may say **FUNCTIONAL STAGING: PASSED**, while **ECONOMIC CALIBRATION: BLOCKED BY PROVIDER ACCOUNTING** and the full controlled gate remain NOT PASSED. Optimization, deduplication, semantic compression and the final benign request stay disabled/gated.

The explicitly requested SHA-256 values and byte lengths cover only known public synthetic bodies at the external client dispatch boundary (provider endpoint or gateway ingress). They are not live captures of the gateway's internal upstream hop; frozen-image mocked upstream preservation evidence remains separate. They must never become production/customer prompt fingerprints. No provider usage offset or normalization is applied. Variance compares identical nonstream B payloads only, with spread percentage explicitly relative to the minimum; observed ranges are not confidence intervals or verified billing semantics.

Earlier launchers below remain available for historical reference; do not start them alongside this checkpoint investigation.

1. Close any unused OpenAI staging launcher waiting for a key. Use one staging runner at a time.
2. Check remaining promotional credit and model access in your Inception account. The reported 10-million-token grant is sufficient for this phase if it is valid and unspent; this harness cannot verify your grant or expiration without authentication.
3. Double-click **Run staging.cmd** in this folder. The launcher starts the loopback gateway/dashboard, verifies frozen files and asks for the Inception key at a hidden terminal prompt. Enter it there only. Keys are never put in shell arguments, history, environment variables, Docker config, files, telemetry or chat.
4. The first phase runs 11 direct synthetic cases, the same 11 through SiriusX NO_OP, four streaming pairs, then six cache trials: at most 36 attempts. Requests are sequential and spaced at least 10 seconds apart. This conservative local pacing is not a promise about your account's rate limit. Any HTTP failure, malformed/missing usage, incomplete stream, quality failure or input parity mismatch stops the run without retries.
5. View the metadata dashboard at http://127.0.0.1:8184/ and `STAGING_REPORT_RC1.md`. The gateway is at http://127.0.0.1:8183/. Existing services on 8080 and the separate OpenAI profile are unchanged.

From PowerShell, the equivalent launcher is `powershell -NoProfile -ExecutionPolicy Bypass -File .\run-staging.ps1` from this folder.

## Limits and pricing

### Next: collect calibration observations without approving optimization

The completed six-request diagnostic found variable input counts on both routes, including direct calls with byte-identical synthetic bodies. All six body checks and quality checks passed. See `INCEPTION_USAGE_FINDING.md`. The official FAQ explains how cached input and reasoning subsets are accounted for, but does not explain these varying input counts or reconcile this account's billing.

Open **Run calibration checks.cmd**, then enter the key at its hidden local prompt. This explicitly observational mode collects the 36 synthetic direct/proxy, streaming and cache measurements under the same cumulative ledger. It records input-count differences as unverified calibration observations. Body integrity, quality, usage validity, model, timeout and budget checks remain hard stops. The original **Run staging.cmd** retains its strict input-count parity stop.

This batch requires room for all 36 attempts before dispatch. Starting from the recorded 34 cumulative attempts and $0.01224805 charged/reserved, it can reach 70 attempts, with at most $0.1214208 newly reserved. It takes approximately six minutes plus provider latency. No key is reused from an earlier run. No automatic retries are performed.

Even a complete calibration batch ends with **NOT PASSED**, economic calibration **UNVERIFIED**, and optimization disabled. `run/calibration-status.json` records that state and outgoing body-check counts. The latest dashboard/report show the new batch; prior diagnostic evidence remains in its separate folder. NO_OP always reports zero input tokens avoided: differences in provider-reported counts are not optimizer token savings. Configured-rate estimates are not invoices or verified promotional-credit deductions.

### Completed input-count diagnostic

The first live phase stopped after 13 successful response-quality checks because case B reported 2,272 input tokens direct and 2,312 through SiriusX. The offline frozen-image test preserved all 22 synthetic request bodies byte for byte; the live count discrepancy is still unresolved.

Open **Run parity diagnostic.cmd**, then enter the Inception key at its hidden local prompt. This is a separate investigation using the **same cumulative ledger and run lock**. It sends the same synthetic case B three times direct and three times through the gateway, alternating routes, without retries or optimization. At least 10 seconds separates attempts. Admission requires room for all six calls before sending any; the maximum new reservation is **$0.0202368**, excluding promotional discounts or credit. Current previous attempts and reservations remain charged.

The HTTP client checks each outgoing body against the synthetic reference only in memory. Direct requests use `Accept: application/json`, matching the frozen nonstream gateway's upstream header. This controls that known header difference but does not prove which header, backend or accounting behavior caused the prior discrepancy. Model, payload, completion cap and quality checks stay fixed.

Reports go into a new opaque run folder under `run/parity-diagnostics/`; its location is printed in the terminal. No original staging receipt, report or dashboard metrics file is replaced. The main dashboard continues showing the earlier parity failure. Any transport/usage/quality failure stops immediately and retains unknown reservations. Even a matching diagnostic sample keeps the overall staging gate NOT PASSED.

Interpret the resulting fixed classification:

- `INPUT_USAGE_VARIES_WITHIN_ROUTE`: repeated identical requests on at least one route reported different input counts. Investigate provider usage repeatability before relying on token-saving calculations.
- `ROUTE_CORRELATED_INPUT_USAGE`: counts were stable within each route but differed between routes. Continue investigating headers, transport and provider behavior; this alone does not identify root cause.
- `MISMATCH_NOT_REPRODUCED`: this six-request sample matched. The earlier failure still needs explanation and a complete NO_OP parity rerun before moving to cache/dedupe validation.
- `INCOMPLETE_DIAGNOSTIC`: inspect the fixed stop code; no inference from an incomplete sample.

No outcome enables optimization, clears the earlier failure, or declares the release production-ready. This launcher is external test infrastructure; RC1 remains unchanged.

The persistent profile ledger enforces **100 attempts, $1 total estimated/reserved value, $0.02 per attempt, 16,384 input tokens, 128 completion tokens and 12,000 JSON bytes**. The completion budget includes reasoning. Reservation uses the entire input cap at uncached rates before dispatch; failures or unknown usage retain the full reservation. An exclusive run lock prevents overlapping runs of this profile. Do not delete the ledger or a live run lock to bypass limits.

The previous OpenAI run recorded one HTTP failure, retaining **1 attempt and $0.0067584** of reservation. `prior-budget.json` captures only that metadata. The new ledger inherits it rather than resetting the overall cap. Before each attempt, a changed old ledger stops the new runner. The launcher refuses to start while the old profile's run lock exists. Close the old interactive runner normally (Ctrl+C) before starting this one; do not delete its live lock. Never run both profiles concurrently. A complete first 36-attempt phase would have shown 37 cumulative attempts. Subsequent runs share the existing ledger; the current baseline and remaining capacity are checked before each dispatch.

Configured conservative rates are **$0.20 input, $0.02 cached input, $0.75 output per million tokens**, checked 2026-09-27. These editable values are an undiscounted documentation snapshot, not application defaults or an invoice. The current launch discount and promotional credit are deliberately excluded from reservation assumptions. Update both `config.json` and `registry.json` together if verified account pricing requires it. [Official model prices](https://docs.inceptionlabs.ai/get-started/models).

At these reservation rates, 36 requests reserve at most **$0.1214208** and **594,432 combined input/completion tokens**; 100 attempts reserve $0.33728. This is a client-side admission/accounting boundary. Byte-based admission plus framing margin is conservative but not an exact provider tokenizer or contractual billing ceiling. The frozen gateway has no cumulative server spend limiter. Use only this controlled runner and check independent account controls.

## Provider contract

The payload uses `max_completion_tokens=128`, `reasoning_effort=instant`, valid `temperature=0.5`, and `diffusing=false`. Diffusion preview chunks contain revised full text and must not be concatenated as ordinary deltas. Standard streamed chunks are framed incrementally as bytes, then decoded only when complete; final usage and `[DONE]` are required. [Chat contract](https://docs.inceptionlabs.ai/api-reference/chat/create-a-chat-completion), [reasoning controls](https://docs.inceptionlabs.ai/capabilities/reasoning-efforts), [streaming modes](https://docs.inceptionlabs.ai/capabilities/streaming).

The reference and FAQ document two usage shapes. The runner accepts flat `cached_input_tokens`/`reasoning_tokens` or nested `prompt_tokens_details.cached_tokens`/`completion_tokens_details.reasoning_tokens`. Counts must agree if both shapes appear. Missing cache counts stop the run; they are never assumed zero. Cache and reasoning subsets are included in their parent totals and are not charged twice. The cache minimum and retention time are undocumented; configured cache probability stays zero, and only actual returned hits are reported. [Usage and caching FAQ](https://docs.inceptionlabs.ai/resources/faq).

Tool calls use a synthetic function with strict arguments; no tool is executed against a real service. Structured JSON, numbers, negations, code and Unicode responses are checked in memory. Sampling is not bit-exact reproducible; deterministic assertions describe the expected synthetic outputs, and any failed output is recorded as failure.

Inception's documented request has no `store` control. This profile omits unsupported OpenAI fields and makes no provider zero-retention claim. Only synthetic public test content is sent. Provider retention is separate from SiriusX's content-blind telemetry and must be checked in your account/terms.

## Frozen deployment and outstanding gate

Image: `sha256:08ec96dae5e18e03722d23f4df570f79f4055f3d3f701bafb38802700fb2a0fe` (local image configuration digest). The 99-file frozen inventory is checked before every run. Container UID/GID 10001, read-only root, capabilities dropped, no-new-privileges, 512 MB RAM, one CPU, 64 PIDs, Docker logging disabled. Built-in mock dashboard and telemetry are disabled. Credentials exist only in active request memory. Host listeners are loopback only. Sole upstream route is an application allowlist, not a firewall egress policy.

The dashboard starts empty and retains only validated metadata receipts. No raw bodies, credentials, embeddings, full-prompt hashes or prompt diff viewer are exposed. No mock run is written into its real run folder.

**CONTROLLED STAGING GATE: NOT PASSED.** This immutable CLI has no candidate producer/provider-native RAG adapter and therefore runs NO_OP. Cache/dedupe strategy validation, infrastructure pricing and the final benign request remain gated. Exit code 2 is expected when the first phase reaches this known limitation. It is not evidence that optimization passed. Application integration remedies must be a separately versioned RC2 preserving frozen privacy/fallback semantics.

The existing full Linux suite (1,476 passing tests) and image verification evidence are referenced separately; this profile adds its own offline contract tests and local denial probes. No authenticated provider test has been performed during preparation.

`start-services.ps1` launches helpers with hidden windows. The WSL helper waits for this specific container so the local Docker host stays active. Stop this gateway with `docker compose -f <absolute-path-to-this-compose.yaml> down` in WSL; its helper exits. The external Python dashboard has no upstream request endpoint. There is no public production deployment.
