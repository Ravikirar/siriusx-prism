# SiriusX Prism — Gemini deterministic deduplication staging

This external study implements the user's nine-case economic experiment without editing frozen RC1. The inherited checkpoint is the completed 22-call Gemini NO_OP calibration: native input counts were stable at 2,584. Inception remains functional PASSED / economic BLOCKED BY PROVIDER ACCOUNTING. Neither earlier journal is reset or replayed.

Only the real frozen DEDUPLICATE executor is offered to the real frozen planner in a separate synthetic adapter. The unchanged frozen gateway relays the already evaluated representation through the native Gemini auth adapter. Its normal pipeline continues to plan NO_OP. No production optimization, semantic compression, routing, pruning, compaction, cache alignment or public deployment is enabled.

## Corpus and safety

The matrix contains SMALL, MEDIUM and LARGE synthetic context sizes, with 10%, 25% and 40% exact duplicated evidence units. Local heuristic estimates are approximately 5K, 20K and 50K tokens; native provider counts may differ and are always reported as observed. No native count is normalized or relabelled as exact heuristic tokenization. Model limits permit all sizes; a conservative 72,000-native-input ceiling and 512-output ceiling bound reservations.

Each distinct fictional unit retains its complete content and source identity. Only explicitly authorized exact duplicate full units are removed. System instructions, 50 versus 500, version 2.1 versus 2.0, negations, constraints, tool definitions, valid tool-call/result history, schema and unique evidence remain intact. The deterministic evaluator compares the explicit idempotent evidence sets after full-unit and non-document-field equality checks; it does not ignore a failed numeric or negation check. Live JSON output must match every expected field. Quality failure discards the economic result.

A random 128-bit public diagnostic nonce appears first in the system prefix and a short non-semantic trial marker appears in evidence units. Both members of each pair share the nonce. Different cases have different nonces. The first redundant copy immediately follows the first unit, so the optimized and original prefixes diverge early. The protected system prefix is identical within a pair. No explicit cache object is created. This mitigates implicit cache reuse but cannot prove misses without cached-token telemetry. A returned positive cached count stops the study. Missing cached usage remains null and **CACHE ECONOMICS remain UNVERIFIED**. [Google caching documentation](https://ai.google.dev/gemini-api/docs/generate-content/caching).

## Economic reporting

Three values remain separate:

1. Provider gross saving: native baseline usage priced at configured uncached rates minus native optimized usage at those rates. Includes candidate and thinking output once. Label: **VERIFIED USAGE AT CONFIGURED UNCACHED RATES**, not invoice saving or proof of cache misses.
2. SiriusX execution cost: measured preparation/adapter resource time priced against the documented conservative warm marginal Cloud Run reference. Label: **MODELLED**.
3. Net saving: provider gross minus modelled execution cost minus a latency sensitivity penalty. Label: **MODELLED**, never directly observed dollars.

The configurable text rates are $0.25 input / $1.50 output including thoughts per million. The account tier remains unknown; they are not frozen authoritative defaults. [Official Gemini pricing](https://ai.google.dev/gemini-api/docs/pricing).

Reference compute uses us-central1 Cloud Run active request-based list prices: 1 vCPU at $0.000024/second and 2 GiB at $0.0000025/GiB-second, plus $0.0000004 per request. Formula: round total local and adapter preparation upward to 100 ms, minimum 100 ms; multiply by $0.000029/second, then add the request fee. Provider generation time is excluded. This is a warm marginal reference, excluding cold starts, idle standing capacity, network and full hosted-gateway TCO. It is not the user's local electricity or cloud bill. [Official reference pricing](https://cloud.google.com/run/pricing).

Latency sensitivity evaluates $0, $0.001, $0.01 and $0.10 per added second without declaring a customer's human-time valuation. The observed pair difference includes local preparation; negative differences incur zero penalty. Results include break-even execution cost and latency valuation. Sequential pair latency includes provider variance, so no speedup claim is made.

All nine cases have 31 local repeats for transform wall/CPU median and nearest-rank P95. A separate tracemalloc pass measures incremental Python allocations across deduplication and deterministic validation, not process RSS. Benchmark time excludes provider generation. The live run measures transform and complete local preparation independently.

The experiment planner uses an explicit $0.000001 absolute saving floor, 0% percentage floor and 1,000 ms transform ceiling so small positive measurements can run. Only DEDUPLICATE is eligible. Frozen production defaults remain unchanged. The zero-latency valuation is one labelled sensitivity scenario, not evidence that unknown latency is free.

## Budget, launcher and journals

The user approved **145 cumulative provider HTTP attempts** while retaining **$1 total / $0.02 per request**, with no retries. The inherited budget is 109 attempts / $0.05660973 estimated or reserved. This study reserves at most 36 calls: countTokens and generation for DIRECT, then countTokens and generation for SiriusX, for each of nine cases.

Maximum new reservation is $0.355824; worst cumulative reservation $0.41243373. A generation reserves at most $0.018768 and each countTokens call retains $0.001 pending billing evidence. Reservations fsync before dispatch; uncertain failures retain the full reserve. The study ledger extends the preserved parent ledgers without rewriting their records. Cross-profile exclusive locks prevent simultaneous provider runners.

`run/manifest.json` contains only fixed case identifiers and non-secret random trial nonces. `run/benchmarks.json`, `run/state.json`, `run/ledger.json` and `run/result.json` contain derived metadata, fixed statuses and known synthetic body digests. Unknown customer bodies are rejected before hashing or dispatch. Request/response text, API keys, headers, cookies and errors containing content are not persisted. Docker and application logging are disabled. Keys use hidden stdin only.

**Run deduplication study.cmd** enters the key only after the local hidden prompt. Completed or stopped journals cannot replay; do not rerun the launcher to repeat successful or uncertain calls. The service binds only to loopback port 8189, uses the exact frozen image and has no stored key. Provider/production timeout semantics remain 30 seconds.

## Validation

33 new tests pass on Windows and network-disabled frozen Linux. They include all nine deterministic transformations, mutation rejection, privacy/route hard gates, native tool/schema mapping, closed metadata, Unicode secrets, byte-fragmented SSE, timeout and HTTP failure without retries, cache-contamination stops, complete mocked 36-call accounting and spend/attempt bounds. The existing 44 Gemini calibration tests were rerun on Windows and pass. Ruff and PowerShell parsing pass. The frozen source/release inventory is reverified before preparation and live execution.

The live [economic proof report](ECONOMIC_PROOF_REPORT.md) is produced at completion or stop. A configured-rate provider saving is not actual paid-dollar reconciliation, general semantic safety, production readiness or a marketing claim.
