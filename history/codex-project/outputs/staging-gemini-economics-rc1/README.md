# Gemini native economic calibration

Completed 2026-09-27. **Live NO_OP functional parity and native input accounting passed. Frozen RC1 is unchanged. Optimization is disabled.** The user-authorized key was supplied through hidden stdin after the local prompt became ready. It was not copied into commands, environment, files, URLs or logs. This completed journal cannot be replayed; do not rerun **Run Gemini calibration.cmd**.

The initial HARNESS_FAILED was a launcher defect before any provider call: cross-profile coordination lock directories were mounted read-only. The external launcher now permits those staging lock writes while keeping the frozen application and release mounted read-only. Lock failures have fixed, content-free error codes. The repaired real container reached its hidden prompt in an offline test before live dispatch.

All 22 HTTP calls returned 200: eleven countTokens preflights and eleven generations. The five identical DIRECT generations each reported 2,584 prompt tokens (minimum/maximum/median 2,584; spread zero). All six alternating DIRECT/SiriusX streamed generations also reported 2,584, matching each preflight. All eleven quality checks and all three SiriusX outgoing-body checks passed; the returned model was `gemini-3.1-flash-lite` throughout. No retry was used.

Gemini omitted cachedContentTokenCount in all eleven generations. Its absence remains unreported, rather than being replaced with zero. Exact dollar reconciliation and synthetic deduplication proof remain pending reliable cache interpretation, declared infrastructure/latency rates and account billing evidence. The run stops here with optimization disabled. See [live report](ECONOMIC_CALIBRATION_REPORT.md) and [verification](run/live-calibration-verification.json).

The cumulative ledger is **109 of 113 attempts / $0.05660973 estimated or reserved**, within the $1 cap. This run added 22 attempts / $0.0182545, including eleven retained $0.001 countTokens reservations. Four attempts remain available only for the gated proof. The original preparation metadata is historical evidence from before this run.

This profile uses stable `gemini-3.1-flash-lite`, native `countTokens`, native `generateContent` / `streamGenerateContent`, and the exact frozen RC1 image on loopback port 8187. A staging-only httpx auth-flow adapter maps the known synthetic chat fixture to native Gemini fields after the unchanged gateway's security and NO_OP pipeline. DIRECT uses the same mapping. Native JSON and SSE responses pass through the frozen gateway without an OpenAI usage conversion. This is external adapter parity, not a claim that RC1 contains a native Gemini integration. [Model documentation](https://ai.google.dev/gemini-api/docs/models/gemini-3.1-flash-lite), [countTokens contract](https://ai.google.dev/api/tokens), [generation and usage contract](https://ai.google.dev/api/generate-content).

## First launch: NO_OP only

The launcher makes exactly five identical DIRECT nonstream generation requests. Each is preceded by a fresh native countTokens request using the full generation input, including system instructions. If their prompt counts or returned model versions vary, or countTokens differs from promptTokenCount, the run stops before SiriusX.

Next it sends these six generation requests, with streaming enabled and the same native semantic body:

1. DIRECT
2. SIRIUSX NO_OP
3. DIRECT
4. SIRIUSX NO_OP
5. DIRECT
6. SIRIUSX NO_OP

Each is preceded by countTokens. Counts must agree across all 11 generations. The observer verifies exact outgoing chat/native body digests and byte lengths against the client's known public fixture. It refuses unknown customer bodies before upstream dispatch or hashing. Quality checks require the exact synthetic expected quantity/version/Unicode answer in active memory; the answer is not written into the run journal.

Gemini's native SSE parser buffers bytes until complete events, handles split UTF-8/CRLF and multiple events per chunk, and requires STOP and final cumulative usage. It does not expect OpenAI `[DONE]` or sum cumulative usage from different chunks. TTFT measures the first visible response text, excluding prior countTokens time. CountTokens and generation wall-clock latencies are recorded separately.

The run records metadata only: operation, route, HTTP status, latency, TTFT, countTokens, promptTokenCount, cachedContentTokenCount, candidatesTokenCount, thoughtsTokenCount, totalTokenCount, returned model version, known synthetic body digests/lengths, parity and quality status, and configured-rate cost estimates. Native values are never normalized. Cached input is included in prompt input, discounted once. Thinking tokens are charged with output once. Missing cached usage remains UNREPORTED and produces a cost range, not an assumed zero. A missing thought count is accepted only when the total equals prompt plus candidates exactly; its missing status is still retained.

The initial launcher **stops after accounting**. It does not enable DEDUPLICATE automatically. No semantic compression, pruning, native compaction, model routing, retry loop or deployment is enabled. HTTP errors, rate limits, timeouts, accounting variance, malformed usage, incomplete streams, parity mismatch or quality failure stop the batch. Failed/uncertain reservations remain retained. Stopped, running and completed journals cannot be replayed.

## Budget and price assumptions

You approved increasing the overall provider HTTP attempt limit to **113** while retaining **$1 total / $0.02 per-request caps**. The parent Inception ledger stays unchanged at **87 attempts / $0.03835523**. Gemini reserves room for 26 HTTP calls: 11 count/generation pairs plus two future proof pairs. No countTokens calls are hidden from the attempt ledger. Cross-profile locks exclude concurrent OpenAI/Inception runners.

Standard paid-tier text price snapshots checked 2026-09-27 are configurable: $0.25 input, $0.025 cached input and $1.50 output (including thoughts) per million. These are staging assumptions, not authoritative RC1 defaults or this account's invoice. [Official pricing](https://ai.google.dev/gemini-api/docs/pricing). The key's billing tier is unknown. A free-tier run cannot establish actual paid dollars saved.

Generation reservations conservatively use 24,576 input tokens plus 512 output/thought tokens: **$0.006912 per generation**. Each countTokens call retains a **$0.001 reservation** pending billing evidence; this is a configured reservation, not an asserted endpoint price. Maximum additional reservation for all 26 calls is **$0.102856**, for a cumulative **$0.14121123**. Actual generation usage settles only against its validated configured-rate upper cost; unknown calls retain the full reserve.

The registry's cache eligibility threshold is conservatively set to the profile input ceiling rather than inventing a model-specific minimum. Observed native cached counts are still priced. No explicit cache objects are created, so no cache storage cost is introduced.

## Later synthetic DEDUPLICATE proof

The separate **Run Gemini dedup proof.cmd** is gated until NO_OP calibration is complete. It also requires declared `optimization_infrastructure_usd_per_second` and `latency_penalty_usd_per_ms` in config.json; both are null now. Unknown overhead cannot mean zero. If cached usage is unreported, exact dollar proof remains gated until reliable interpretation is established.

The external adapter uses the real frozen planner, DEDUPLICATE executor, deterministic evaluator and fallback controller. It removes only exact copies from 96 fictional context units explicitly declared idempotent. Distinct facts, source references, numbers, negations and the system prefix are preserved. This is a narrow synthetic experiment, not a general context-removal guarantee. RC1's normal gateway continues to plan NO_OP.

Only two generation calls follow: DIRECT original and SiriusX with the externally deduplicated representation, each preceded by countTokens. No successful calibration call repeats. The proof reports original/forwarded input, cached input, candidate/thinking output, configured-rate target costs, measured local/gateway preparation overhead, latency penalty, net saving and percentage, TTFT/total latency differences and quality. It enforces frozen absolute/percentage savings and latency limits. A token reduction alone cannot pass. Invoice reconciliation and broader performance/quality generalization remain unverified; no marketing claim is made.

## Offline validation

**44 tests pass on Windows and the frozen Linux image with networking disabled.** They include native usage arithmetic, cache/think fields, byte fragmentation, Unicode, malformed JSON/message fuzzing, whole 22-call accounting and four-call proof sequences using TEST DATA, no retries, hidden-prompt ordering, journal redaction guards, immutable planner/core execution, actual frozen gateway privacy/route stops, timeout credential cleanup, native body/stream parity, inaccessible coordination locks and preservation of an existing lock. Existing OpenAI tests (31) and Inception regressions (106) retain their earlier passing verification. Ruff and PowerShell parsing pass after the launcher repair; Compose validation remains unchanged. All 21 post-run metadata, ledger, privacy and frozen-inventory checks pass.

Use this workspace's installed frozen wheel and WSL Docker image through the launcher. No new dependencies or image rebuild is required. The local gateway is keyless; stopping it uses `docker compose -f <absolute compose.yaml path> down` in WSL. Production provider timeouts remain 30 seconds.

Inception remains separately recorded as **Functional staging: PASSED; Economic calibration: BLOCKED BY PROVIDER ACCOUNTING.**
