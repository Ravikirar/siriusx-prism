# Controlled RC1 staging

RC1 is preserved at `../releases/v0.1.0-rc.1`. The image ID is `sha256:08ec96dae5e18e03722d23f4df570f79f4055f3d3f701bafb38802700fb2a0fe` (local image configuration digest, not a published registry manifest). No RC1 artifact was rebuilt or replaced. There is no Git repository to tag; `RELEASE_IDENTITY.json` is the release identifier and 99-file hash inventory.

OpenAI was selected by the user. The staging model is the pinned `gpt-4.1-mini-2025-04-14` snapshot. Standard text rates are an editable documentation snapshot: $0.40 input, $0.10 cached input, $1.60 completion per million tokens, checked 2026-09-26. These are not authoritative defaults or a verified account invoice. Update both config and registry together if account pricing differs. [Model documentation](https://developers.openai.com/api/docs/models/gpt-4.1-mini), [Chat Completions contract](https://developers.openai.com/api/reference/resources/chat/subresources/completions/methods/create), [Caching contract](https://developers.openai.com/api/docs/guides/prompt-caching).

The staging gateway is at http://127.0.0.1:8181 and the separate metadata dashboard at http://127.0.0.1:8182. The existing app on port 8080 is untouched. The dashboard starts empty and reads actual harness receipts; it does not present RC1's bundled mock fixtures as real traffic.

## Run the first provider phase

1. Use a dedicated OpenAI staging project/key with access to the pinned model. Do not use a production key. Check project/account spend controls and pricing separately.
2. Open `Run staging.cmd` on this Windows host, or run `powershell -NoProfile -ExecutionPolicy Bypass -File .\run-staging.ps1` from this folder.
3. Enter the staging key only at the hidden prompt. No key argument, environment variable, file, shell-history entry, browser field or chat paste is needed. The key is held in harness request memory and forwarded through gateway request memory; it is never placed in Docker configuration or worker environments.
4. The harness runs 11 direct synthetic cases, the same 11 through SiriusX NO_OP, four direct/proxy streaming pairs, then three direct and three proxy cache trials: at most 36 billable attempts per complete run. It stops immediately on error, missing usage, malformed/truncated stream, parity mismatch, quality failure or cap exhaustion. There are no retries. The final benign request is withheld until the outstanding optimization/calibration gates pass.
5. Inspect `run/metrics.json`, `run/requests.jsonl`, `run/spend-ledger.json`, and `STAGING_REPORT_RC1.md`. Exit code 2 means the full gate remains unpassed, including the expected missing dedupe integration. It is not permission to enable optimization.

The cumulative ledger enforces 100 attempts, $1 total estimated/reserved cost, and $0.02 per request across reruns. A whole 16,384-token context at uncached pricing plus 128 completion tokens is reserved before each call. Failed calls and unknown usage retain their full reservation. A single exclusive lock prevents overlapping harness runs. Do not delete/reset the ledger to work around a cap. A stale lock after a killed run requires operator inspection; unknown reservations remain charged.

These are **client harness limits**, not a new server-side spending API. The frozen RC1 gateway does not have a cumulative spend limiter; use it only through this controlled harness. Do not hand its address and credentials to another client. Admission uses byte length plus a conservative framing margin; this is not an exact tokenizer or a contractual provider billing ceiling. Returned usage is checked against the reservation and the run stops on overrun. Provider/account controls are needed for an independent billing boundary.

The immutable container has no credentials, disabled Docker logs and disabled built-in telemetry/mock dashboard, one ASGI process, two warm workers, callback concurrency 1, queue depth 1, 512 MB RAM, one CPU, PID limit 64, read-only filesystem, no capabilities and no-new-privileges. It binds only the Docker host's loopback port 8181. Gateway egress can reach its sole configured HTTPS endpoint; this is an application allowlist, not a firewall egress allowlist.

## Start/stop services

From WSL with Docker running, use the absolute Linux path to this compose file:

```sh
docker compose -f /mnt/c/Users/Admin/Documents/Codex/2026-09-26/https-chatgpt-com-share-6ab730e7-0e6c/outputs/staging-rc1/compose.yaml up -d
docker compose -f /mnt/c/Users/Admin/Documents/Codex/2026-09-26/https-chatgpt-com-share-6ab730e7-0e6c/outputs/staging-rc1/compose.yaml down
```

On Windows, `start-services.ps1` starts both helpers in hidden windows only when unavailable. `run-staging.ps1` calls it before asking for a key. The dedicated WSL helper waits for this container to stop, keeping the WSL Docker daemon active without changing global WSL settings. A bare detached Docker start on this host was insufficient: the host stopped Docker after its last WSL client exited. Stop the container with compose down; the host helper then exits.

Run `dashboard.py` with the existing frozen-wheel Python environment to start the separate loopback dashboard. No credentials are needed. It has no paid-request or raw-content endpoint. The dashboard rejects malformed records and nested or unknown fields, renders with text nodes, serves no arbitrary filesystem paths, and disables access logging.

## Outstanding gate requirements

The frozen CLI uses `GatewayPipeline(..., candidates=None)`, which always selects NO_OP for allowed non-bypass requests. RC1 deduplication removes trusted duplicate units from `retrieved_documents`; the OpenAI Chat Completions contract uses messages, not that internal RAG extension. The CLI also has no actual request-decision telemetry exporter, no configurable output-token estimate/cache-hit probability, and its bundled metadata dashboard is mock data. Therefore this harness deliberately cannot declare the full staging gate passed or enable dedupe. NO_OP/cache observations are still useful and do not require altering RC1.

Any application remedy must be an isolated `0.1.0-rc.2` source/release. Required scope: a provider-native RAG representation adapter with direct/proxy parity, a trusted candidate producer, explicit exact-duplicate authorization and deterministic representation evaluator, content-blind actual decision/economic observations, configurable cache/output estimates, and measured infrastructure/latency overhead. Preserve frozen planner/privacy/fallback semantics. Re-audit any new integration; the RC1 security assessment applies to its exact shipped runtime, not arbitrary plugins.

Costs are calculated from observed usage, including cache discounts exactly once. Direct-first execution can warm the cache. The dashboard distinguishes observed paired price difference from attributable optimizer saving, which is zero for NO_OP before unpriced infrastructure overhead. A streaming TTFT starts at the first content or tool delta; nonstream TTFT is unavailable. Truncated streams or missing final usage are rejected, not reconstructed or silently dropped. Synthetic responses are evaluated in memory and discarded. Store=false is sent; provider-side retention is outside SiriusX telemetry and must be checked in account policy.

No public production deployment or semantic compression phase has been authorized by this staging setup.
