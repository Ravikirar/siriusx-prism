# SiriusX Context Optimizer — RC1

RC1 is a self-hostable Python 3.12+ gateway with a static metadata dashboard. The authoritative semantic version is `siriusx_optimizer/version.py`; wheels use PEP 440 normalization. See SECURITY.md, PRIVACY.md, release notes, AUDIT.md, and the generated `dist/RELEASE_MANIFEST.json` for boundaries and verification. This phase does not publish or deploy the release.

## Reproduce the local release

Create a fresh virtual environment. On Linux use `requirements/dev-linux.lock`; on Windows use `requirements/dev-windows.lock`. Install with `python -m pip install --require-hashes -r <lock>`. Build tooling uses the matching `build-linux.lock` or `build-windows.lock`. No source checkout or developer runtime is needed to install the wheel: install the runtime lock and then `python -m pip install --no-deps dist/<wheel>.whl`.

```sh
npm ci --prefix dashboard --ignore-scripts --no-audit --no-fund
npm run build --prefix dashboard
# Set this once per release; use the same timestamp for repeated builds.
export SOURCE_DATE_EPOCH=$(date +%s)
python scripts/build_release.py
python scripts/build_container.py
```

The build copies an explicit clean file allowlist into a temporary staging directory. It normalizes tar ownership/timestamps and uses SOURCE_DATE_EPOCH for wheel and build identity. Manifest hashes cover the wheel, source distribution, dashboard archive, and locks. Do not regenerate locks or change dependencies just to reproduce a release. Build with the lock versions and pinned Docker base digest. Test/report outputs and image metadata are added to the manifest after verification.

To test the installed artifact, run `scripts/verification/artifact_runner.py` from a separate verification directory with no source package on PYTHONPATH. It verifies that imports resolve to site-packages and uses synthetic mock providers. Those verification scripts and synthetic secrets are excluded from release archives and the final container.

## Local self-hosting and process model

The generated image is tagged with the version and the local `siriusx-optimizer:rc1` alias. Compose uses an already-built image and never pulls or publishes it. Copy `.env.example` to a local `.env`, configure a trusted registry and explicit allowed routes/privacy, then use `docker compose up -d`. The example registry contains clearly marked TEST DATA and an unreachable `.invalid` endpoint; it is not a current price list or live provider configuration. Invalid settings refuse startup with a fixed error. UNKNOWN privacy and an empty allowlist block forwarding.

The default is **one ASGI process**, two concurrent isolated callbacks, four empty warm workers, queue depth eight, and fixed per-stage/total budgets. Every isolated worker executes one call and is reaped. Do not multiply the internal pool by supplying Uvicorn worker counts or treating WEB_CONCURRENCY as a scaling control. Scale separate containers horizontally. Each container has at most four replenisher threads, a bounded request-preparation pool, and bounded callback/watchdog activity. Budget RAM for the gateway plus up to the configured warm pool, concurrent active workers, and bounded replacements; CPU throttling increases warmup/replacement latency and may cause safe capacity/timeouts. Default Compose limits are one CPU, 512 MiB RAM, and 96 PIDs.

PID 1 runs the executable directly; Compose adds an init process to relay signals/reap unrelated descendants. SIGTERM/SIGINT trigger Uvicorn shutdown, stop admission, finish/cancel requests within the configured server deadline, close request-scoped upstream clients, and close/reap active and idle plugin workers through ASGI lifespan. Compose allows 35 seconds around the default 20-second graceful request deadline and worker cleanup. No telemetry queue requires a flush: JSON-line metadata writes are synchronous and close each write.

The security-closed linux/amd64 image materializes the same pinned Debian/Python filesystem after removing unused OS packages. It has no shell, package manager, archive CLI or build toolchain; use Python-based probes rather than shell commands inside the container. The interpreter, all application dependencies and native library versions remain unchanged. See `dist/DEPENDENCY_SECURITY_ASSESSMENT.md`; closure is specific to the shipped code/configuration, and custom SQL/plugins require new review.

The container runs as UID/GID 10001, with a read-only root filesystem in Compose, all capabilities dropped, no privilege escalation, and a bounded `/tmp` tmpfs. Provider registry mounts read-only. No persistent volume is needed by default. The explicit `docker-compose.telemetry.yml` overlay enables a named metadata volume; it does not add a database or automatic request tracing. `/health/live` reports process liveness; `/health/ready` requires initialized services and an operational pool; `/version` exposes path-free release identity. Access logs are disabled, and operational logs never format arbitrary message/exception data.

Credentials arrive in each request's Authorization header, never through an image, registry, CLI argument, or provider-key environment setting. Spawn workers inherit ambient environment, so keep unrelated secrets out of it and run only trusted extension callbacks. Isolation is not hostile-code sandboxing. RC1's production dashboard and `/api/metadata` expose synthetic TEST DATA only. Candidate/adapters are supplied through the existing Python integration API; the default launcher uses NO_OP and does not invent safe pruning permission, compression quality, or native adapters when feature flags are enabled.

For rollback, retain the previous wheel, manifest and immutable local image ID or registry digest from your own later publishing workflow. Set `SIRIUSX_IMAGE` to that identity and recreate the local service. There is no database schema migration in RC1. Never use the mutable `rc1` alias as a rollback identifier.

This repository contains immutable Python 3.12 domain contracts, configurable economic estimates, an ephemeral request analyzer, a pure request planner, metadata-only telemetry sinks, deterministic evaluation with provenance and fallback gates, planner-selected strategies, an opt-in FastAPI/httpx gateway, conservative context intelligence, and a lightweight mock developer dashboard. The gateway forwards only to explicitly configured provider endpoints. There is no telemetry database or service and no built-in provider route or authoritative price default.

```text
siriusx_optimizer/
    __init__.py
    contracts.py
    enums.py
    config.py
    pricing.py
    provider_registry.py
    economics.py
    analyzer.py
    tokenization.py
    structure.py
    planner.py
    strategy_estimator.py
    telemetry.py
    telemetry_schema.py
    evaluation.py
    fallback.py
    provenance.py
    context/
        __init__.py
        classifier.py
        active_state.py
        provenance_ledger.py
        query_rewriter.py
    strategies/
        __init__.py
        base.py
        noop.py
        cache_align.py
        deduplicate.py
        prune.py
        native_compaction.py
        semantic_compression.py
        model_route.py
    gateway/
        __init__.py
        app.py
        pipeline.py
        providers.py
        streaming.py
        security.py
tests/
    test_contracts.py
    test_pricing.py
    test_economics.py
    test_analyzer.py
    test_tokenization.py
    test_planner.py
    test_strategy_matrix.py
    test_telemetry.py
    test_telemetry_privacy.py
    test_evaluation.py
    test_fallback.py
    test_provenance.py
    test_gateway.py
    test_streaming.py
    test_security.py
    context/
        test_classifier.py
        test_active_state.py
        test_provenance_ledger.py
        test_query_rewriter.py
        test_privacy.py
    strategies/
        conftest.py
        test_execution_contract.py
        test_chunks_and_cache.py
        test_hooks_and_routing.py
        test_controller_and_privacy.py
pyproject.toml
dashboard/
    index.html
    app.mjs
    styles.css
    fixtures.mjs
    metrics.mjs
    serve.mjs
    package.json
    tests/
        metrics.test.mjs
        server.test.mjs
        ui.browser.mjs
    README.md
README.md
```

## Run tests

From this directory with Python 3.12 or later:

```sh
python -m pip install -e ".[test]"
python -m pytest
```

All domain contracts are frozen, slotted, keyword-only dataclasses. Python constructors require enum instances. `to_dict`, `to_json`, `from_dict`, and `from_json` support nested contracts, UUIDs, and enums; unknown fields, duplicate JSON keys, invalid numeric values, and unsafe decision combinations are rejected. Domain modules require no external runtime dependencies. Install `.[gateway]` for FastAPI, httpx, and Uvicorn; the test extra includes FastAPI/httpx for the complete suite.

## Architectural assumptions

- Privacy UNKNOWN fails closed, like BLOCKED. Forbidden destination routes and privacy reason codes require STOP, STOP fallback, and no raw forwarding. The original route must be allowed independently for any raw fallback.
- Decisions include privacy, original/destination route permission, and quality gate context in addition to the requested fields. These are required so decision validation can enforce hard gates without depending on a future planner.
- PRUNE_CONTEXT, NATIVE_COMPACTION, SEMANTIC_COMPRESSION, and MODEL_ROUTE are potentially lossy and require PASS, known risk, and confidence at or above the configured floor. DEDUPLICATE is reserved for exact, semantics-preserving deduplication; approximate deduplication must use a lossy strategy.
- `minimum_net_saving_percent` uses 0–100 units. Probabilities and confidence use 0–1. `expected_token_reduction` is an integer count. `quality_risk` is a failure probability. Unknown quality uses `None`, never an assumed zero.
- Stable prefix and dynamic tokens partition the original input. Duplicate, low-relevance, and tool-schema counts are overlapping annotations; they need not sum to input tokens. Tokenizer accuracy and vision accounting belong to the future analyzer.
- Request IDs must be random UUID4 values; production callers must generate them with `uuid4()`. Providers/models are metadata identifiers; do not embed user content in them.
- Explanation is an immutable tuple of ReasonCode values rather than unrestricted text. This keeps the explanation metadata-only. A future UI can render reason codes into fixed descriptions.
- Prices permit three-letter currency codes; all fields suffixed `_usd` require conversion to USD before planning. Costs are finite nonnegative floats except expected net value, which may be negative in a rejected estimate. Long-context rates require a positive threshold and input rate. Pricing/capability data must come from verified provider configuration later.
- Cached prices may be unknown (`None`). No live price assumptions are embedded. `config.py` contains conservative example policy values, not empirically calibrated quality claims.
- A policy's `raw_fallback_allowed` is permission, not an unconditional action. `permits_raw_fallback(features)` also checks privacy and the original route. `fail_open_on_optimizer_error` cannot override these checks.
- A STOP fallback means an already blocked decision. For an otherwise permitted optimized decision that cannot fall back to raw, use NONE; future execution must return a blocked/error result if optimization fails.
- Domain contracts validate legality. The pure planner layers policy, quality, capacity, and economic selection over these contracts. Live route verification and evaluator calibration remain external responsibilities. Cache discounts are represented once, not subtracted again after cache-aware cost comparison.
- Feature and decision contracts are not a telemetry export schema. The dedicated telemetry layer allowlists fields and trusted deployment labels, buckets measurements, and rejects raw payloads, outputs, credentials, embeddings, and user-content representations.

The earlier JavaScript draft was retired into workspace scratch storage when this Python-only phase was supplied; it is not part of this repository.

## Economic estimates

The second phase adds configurable prices, an in-memory provider registry, and pure economic comparison. The frozen privacy and fallback contracts are unchanged. There are no network calls, raw-content processing, or telemetry exports.

`PricingSchedule` is a Decimal companion to the existing float-based `ProviderPricing` contract. Configure exact values with `Decimal` or decimal strings. Existing contracts can be adapted with `PricingSchedule.from_contract`. The registry starts empty and requires explicit matching pricing/capability records for every provider/model. All prices in tests are synthetic **TEST DATA**, not authoritative vendor prices.

`TokenUsage.cacheable_input_tokens` describes a potential cacheable pool. Expected cached tokens equal that pool times cache-hit probability; expected uncached tokens equal total input minus expected cached tokens. Below the configured cache minimum, or without cache support, billing is uncached. Callers must establish exact-prefix eligibility before claiming a cacheable pool. Unknown cached pricing with a nonzero expected hit raises an error rather than inventing a discount.

```python
from decimal import Decimal
from siriusx_optimizer import evaluate_economics, select_best_strategy

# features, policy, candidates, and registry contain metadata/configuration only.
estimate = evaluate_economics(
    features, candidates[0], policy, registry,
    latency_cost_per_ms_usd=Decimal("0.00001"),
)
best = select_best_strategy(
    features, candidates, policy, registry,
    latency_cost_per_ms_usd=Decimal("0.00001"),
)
```

The optimized total includes target input/output billing, compressor inference cost, infrastructure, added-latency penalty, and failure probability times customer failure cost. Net value is baseline total minus optimized total. Absolute savings and percentage margins use inclusive comparisons; added latency must be at or below the policy limit. Economic eligibility is separate from privacy, route, quality, capability, and strategy permissions; ranking requires both sets of gates. The returned estimate cannot authorize forwarding.

`cache_discount_destroyed_usd` is the nonnegative decrease in expected monetary cache benefit between baseline and candidate. Candidate billing already accounts for its resulting cache distribution: this field is explanatory and is never added to optimized cost. For model routing, it compares benefits at the respective configured model rates. A cache surcharge is not treated as a discount.

Unknown failure probability yields unknown quality loss, total cost, and net value; it cannot win ranking. At zero baseline, a zero-cost candidate has zero percent saving; a positive-cost candidate has undefined percentage (`None`) and is rejected. With zero configured margins, zero net value meets economic thresholds but is not selected, preserving the frozen rule that optimization requires positive value. Equal net values prefer lower added latency, then candidate ID. Duplicate IDs are rejected.

Long-context pricing applies to the full request when input count strictly exceeds the configured threshold. An omitted long-context output price inherits the ordinary output rate; an omitted cached rate remains unknown. Providers with other tier rules must normalize configuration before quoting. Quotes reject estimated input plus output beyond the configured context window. Non-USD rates require explicit conversion before cost comparison. Arithmetic uses a local precision of 50 digits and does not round monetary estimates to cents.

Compressor cost is an explicit supplied estimate in USD; it can be computed with `registry.quote` using compressor input and output token counts. Infrastructure costs default to zero and latency penalty defaults to a zero rate unless configured; these defaults are assumptions, not measured costs. A baseline infrastructure estimate may also be supplied for fair comparisons. Sunk/common costs should be modeled consistently on both sides.

`select_best_strategy` returns `None` if no positive eligible candidate remains. It does not choose a fallback action. `plan_request` applies the frozen contracts to decide NO_OP, RAW_FORWARD, or STOP. NO_OP and RAW_FORWARD cost inputs must preserve the original route and token/cache usage exactly.

## Ephemeral request analysis

`analyze_request` inspects the caller's request during one function call and returns only `RequestFeatures`. Four backward-compatible metadata fields were added to that contract: `chat_turn_count`, `tokenizer_confidence`, `tokenizer_exact`, and `stable_prefix_reusable`. Old serialized features still deserialize using conservative defaults. Privacy and fallback semantics are unchanged.

```python
from siriusx_optimizer import AnalysisContext, PrivacyStatus, analyze_request

features = analyze_request(
    incoming_request,
    capabilities=trusted_provider_capabilities,
    policy=customer_policy,
    context=AnalysisContext(
        privacy_status=PrivacyStatus.ALLOWED,
        original_route_allowed=True,
        estimated_output_tokens=1000,
    ),
)
```

Supported request structure:

- `messages`: required array of system/developer/user/assistant/tool messages. Content is text, `None`, or supported text/image parts. `name`, `tool_call_id`, and `tool_calls` contribute to estimates.
- `system`: optional separate text system instruction, ordered before other components.
- `tools`: optional array of JSON tool/schema definitions. In-memory JSON serialization contributes to counts; no altered request is returned.
- `few_shot_examples`: optional static message examples placed before ordinary messages. An explicit `static: false` prevents prefix attribution.
- `retrieved_documents`: optional array of objects with text `content`. Exact extra copies are duplicate candidates. Only explicit `relevant: false` annotations contribute low-relevance candidates; similarity, scores, or vocabulary never establish irrelevance.
- `optimization`: optional boolean `high_stakes`, `bypass`, `allow_semantic_compression`, and `allow_model_routing` flags. Optimization permission requires request opt-in and policy permission, allowed privacy, and no bypass. Trusted high-stakes/bypass context flags cannot be disabled by the payload.

The supported part types are `text`/`input_text`, `image_url`/`input_image` with URL or file ID metadata, and `image` with base64 or URL source metadata. Image source strings are never downloaded, decoded, hashed, or sent to token counters. Images use a configurable placeholder estimate and lower overall confidence. Unsupported parts, malformed arrays, or mismatched request model metadata cause a sanitized `AnalysisError`; they are not silently dropped or raw-forwarded.

Only a contiguous leading sequence of invariant instructions and explicitly static examples counts as potential stable prefix. A later system message cannot reopen a prefix after dynamic content. System/developer messages are potential invariant material by default; mark varying instructions with `static: false`. Tool definitions count toward the prefix only when a trusted adapter explicitly sets `StructureConfig(tools_before_messages=True)` and they are not marked `tools_static: false`. Otherwise tool tokens remain dynamic. Multimodal content, tool outputs, and function calls are not inferred invariant.

`stable_prefix_reusable` means structural potential, not proof that another request has the identical prefix. No previous request is retained or compared. Cache eligibility depends on provider support and estimated stable-prefix size. A hit probability is never inferred; the caller may supply a metadata-only probability in `AnalysisContext`, and it is set to zero when cache-ineligible. Estimated counts may be wrong near cache thresholds. Native compaction availability comes directly from capabilities; policy permission remains separate.

`chat_turn_count` counts user messages in ordinary chat history, excluding top-level few-shot examples. Duplicate estimates are limited to exact, nonempty retrieved-document copies and never classify repeated user instructions or model outputs as removable. These are candidate counts, not authorization to remove evidence. Duplicate and low-relevance annotations can overlap.

The default `HeuristicTokenCounter` estimates UTF-8 bytes divided by four. This is neither an exact model tokenizer nor a guaranteed bound. English, Devanagari, emoji, and code may differ substantially; confidence values are conservative indicators, not calibrated probabilities. `FunctionTokenCounter` adapts a trusted local tokenizer count function; custom plugins may implement the `TokenCounter` protocol directly. Every counter must return a validated `TokenCount`. Exact text counts are supported, but the analyzer keeps whole-request `tokenizer_exact=False` because framing, per-part token boundaries, and image costs remain estimates. `StructureConfig` makes these approximations configurable.

Privacy and original-route permission come from trusted `AnalysisContext`, never from payload claims. Provider/model labels come from trusted capabilities, not user text. Output token and latency estimates come from context rather than treating a request's maximum-output cap as its expected output. API-key and unrelated transport fields are not read or counted. This supported structural format is not a complete adapter for every provider wire format.

The implementation has no prompt cache, message history storage, embeddings, content digests, disk writes, logs, or global request state. Exact duplicate checks use ephemeral string comparisons. Returned objects contain only counts, probabilities, flags, enums, random UUID4, and trusted metadata identifiers. Error wrappers discard internal failed frames and secret-bearing exception chains. Caller-owned requests remain unchanged and remain under caller control; Python does not promise secure memory erasure. Caller-supplied tokenizer plugins are trusted code and must themselves obey the no-retention/no-transmission contract.

## Pure request planner and strategy estimator

`plan_request(features, pricing, capabilities, policy, candidates)` accepts only the existing typed metadata contracts and candidate `StrategyEstimate` values. It returns a `PlannerDecision` without receiving a payload, exception object, callback, registry, or execution client. Given the same inputs, selection is deterministic and inputs are unchanged.

```python
from siriusx_optimizer import Strategy, StrategyProjection, estimate_strategy, plan_request

# Supply derived projections and evaluated quality; no content enters these calls.
projection = StrategyProjection(
    strategy=Strategy.PRUNE_CONTEXT,
    input_tokens=20000,
    output_tokens=1000,
    quality_failure_probability=0.001,
    quality_confidence=0.995,
)
estimate = estimate_strategy(features, pricing, capabilities, policy, projection)
decision = plan_request(features, pricing, capabilities, policy, (estimate,))
readable_explanation = decision.explanation_text
```

Projections must be supplied explicitly; the estimator does not fabricate compression ratios, inferred quality probabilities, or evaluation passes from token counts. Unknown quality produces unknown total/net value (`None`). `StrategyEstimate.confidence` is the quality-eligibility confidence used by the planner; callers must supply evaluated values, not an uncalibrated heuristic score. Target billing, compressor cost, infrastructure cost, latency penalty, and quality expected loss use Decimal arithmetic internally. Legacy float-based contracts remain the serialization boundary.

Strategy estimates gained backward-compatible metadata fields for destination provider/model/permission/capacity, projected input/output tokens, infrastructure, latency penalty, total cost, and explicit lossless-native-compaction status. Provider route decisions require explicit destination metadata for MODEL_ROUTE; the estimator requires destination pricing and capabilities for that strategy. `expected_net_value_usd` can now be `None` to represent unknown quality risk honestly. Considered estimates are normalized to the planner's current customer failure cost; supplied total/net values cannot override recomputation.

Decision order is privacy/route gate, explicit user bypass, policy/high-stakes restrictions, quality eligibility, then economics. Privacy UNKNOWN still fails closed. This phase interprets `original_route_allowed` as the intended request-route permission: if forbidden, planning stops before any strategy can rescue it. An explicitly forbidden proposed destination also stops the entire request, including bypass. Missing permission on a changed model route makes that candidate ineligible; it never inherits original-route permission.

Lossy pruning, semantic compression, model routing, and native compaction require known failure probability and confidence at or above the configured floor. High-stakes requests additionally require `allow_high_stakes_lossy_optimization=True`. Pruning has an explicit `allow_context_pruning` permission (default True for compatibility). Semantic compression and model routing require both request and policy opt-in; native compaction requires policy permission plus provider availability. `native_compaction_lossless=True` is reserved for explicitly verified lossless compaction; it only relaxes the high-stakes lossy restriction, not the frozen serialized decision's confidence/known-risk validation. Exact DEDUPLICATE remains a lossless strategy.

Economic selection requires positive net value, inclusive absolute and percentage margins, and the added-latency ceiling. Cache discount destruction is explanatory, not an extra fee. Equal net values prefer lower latency, lower known failure probability, then a stable ordering of strategy/destination and serialized metadata. The original request is the implicit NO_OP economic baseline; candidate NO_OP estimates cannot turn it into an optimization. The planner rejects projected input plus output beyond destination capacity. Requests that cannot fit the original context window currently STOP; automatic recovery from a too-large original request is outside this phase.

If no eligible candidate remains, the planner returns NO_OP. A known below-floor quality rejection with no safe alternative returns RAW_FORWARD when policy and original-route permission allow, otherwise STOP. Unknown quality alone disables lossy optimization and leaves NO_OP. A surviving safe candidate can win even when another candidate fails quality.

`fallback_decision(features, pricing, capabilities, policy, reason)` handles typed OPTIMIZER_FAILED, COMPRESSOR_FAILED, EVALUATOR_FAILED, QUALITY_BELOW_FLOOR, PRIVACY_POLICY_BLOCKED, and PROVIDER_ROUTE_FORBIDDEN events. It never accepts an exception message. Raw fallback requires allowed privacy, an allowed original route, and the policy's raw-fallback permission; optimizer failures also respect `fail_open_on_optimizer_error`. Privacy and route failures always STOP. A selected optimization without raw-fallback permission uses NONE, preserving the frozen STOP/fallback contract.

Readable explanations are generated from fixed reason codes and numeric metadata via `decision.explanation_text`; serialized `explanation` stays structured and cannot carry arbitrary narrative text. Decisions include `target_provider` for routed-model identity. `cost_estimates_available=False` identifies early privacy stops or failures where pricing was unavailable; legacy numeric cost fields use zero placeholders in those cases and are not claims that inference would be free. Explicit bypass preserves its reason even if unrelated optimizer pricing is unavailable. The planner performs no API calls, prompt rewriting, or telemetry writes.

## Content-blind telemetry

`TelemetryRecord` is a separate, frozen, flat export schema. `build_telemetry_record` accepts only typed request features, planner decisions, and derived observations; it never receives a prompt, message array, model output, credential, or exception. Telemetry is explicit and opt-in: neither the analyzer nor planner writes events. Privacy and fallback semantics are unchanged.

```python
from datetime import datetime, timezone
from siriusx_optimizer import (
    JSONLineMetadataSink, TelemetryLabels, TelemetryObservation,
    build_telemetry_record,
)

# Configure labels from trusted deployment configuration, never request content.
labels = TelemetryLabels(
    allowed_routes=frozenset({("configured-provider", "configured-model")}),
    optimizer_versions=frozenset({"0.1.0"}),
    planner_policy_versions=frozenset({"1.0"}),
)
record = build_telemetry_record(
    features, decision,
    labels=labels,
    timestamp=datetime.now(timezone.utc),
    observation=TelemetryObservation(),
)
sink = JSONLineMetadataSink("metadata.jsonl", labels=labels)
sink.write(record)
```

The route catalog defaults to empty and rejects unconfigured provider/model pairs. Version labels also require an allowlist. Records contain random UUID4 request IDs, hourly UTC timestamps, enum values, booleans, approved labels, bucketed counts/ratios/latencies, and estimated USD costs rounded to `Decimal("0.0001")`. Missing cost estimates are `None`. Optimized token counts, observed latencies, cache usage, and native-compaction usage stay unknown unless explicitly supplied as observations; a planned strategy does not prove execution. Evaluator results are PASS/WARN/FAIL/UNKNOWN.

Token buckets are 0, 1–1023, 1024–8191, 8192–32767, 32768–131071, and 131072+. Document-count buckets are 0, 1–4, 5–15, 16–63, and 64+. Stable-prefix ratios use zero, four quarter-range buckets, and exactly 100%. Latencies use unknown, zero, and ranges split at 50, 200, 1000, and 5000 milliseconds. Serialization exports only the public schema; configuration, considered strategies, and explanations are excluded.

All sinks use the same strict validation, including `NullTelemetrySink`. `InMemoryTelemetrySink` keeps validated copies under a configurable capacity and provides tuple snapshots for tests. `JSONLineMetadataSink` appends one validated record per UTF-8 line for local development. It checks every existing line before its first append and refuses invalid files without modifying them. A sink instance supports concurrent threads; coordinating multiple processes or external file changes is outside this implementation.

The redaction guard rejects sensitive keys, including normalized spelling variants, inside nested dictionaries and arrays. Unknown schema fields and invalid values are also rejected. Rejection is atomic for validation failures: nothing is silently sanitized or stored. Errors use fixed messages without echoing keys, values, file paths, payload-bearing exception chains, or parser diagnostics. The telemetry modules do not log. Tests cover synthetic credentials and prompt/output secrets, Unicode secrets, nested rejection, tampered records, safe errors, concurrent writes, and thousands of metadata-only events.

## Evaluation, provenance, and fallback

`evaluate_representation` inspects original and optimized strings only during the active call. It returns an immutable `EvaluationResult` with status, confidence, fixed failed-check codes, five integrity statuses, a structured semantic summary, and measured evaluator latency. No excerpts, entities, variables, numeric values, source references, or exception messages enter the result. There are no disk writes, logs, embeddings, content hashes, provider calls, or automatic telemetry writes.

```python
from siriusx_optimizer import evaluate_representation, resolve_evaluation

evaluation = evaluate_representation(
    original_text, optimized_text,
    protected_entities=("Acme Corporation",),
    promises_code_integrity=True,
    original_facts=original_facts,
    optimized_facts=optimized_facts,
    semantic_evaluator=trusted_local_evaluator,
)
gate = resolve_evaluation(
    evaluation, current_features, pricing, capabilities, policy,
    destination_route_allowed=current_destination_permission,
)
# Execution may use optimized_text only when gate.use_optimized is True.
```

Deterministic checks preserve English negation/restriction cues and modal obligations, including entire constraint-bearing sentences/lines to guard scope changes. They compare numeric tokens, common units, currency symbols, percentages, dates, versions, and IDs; template variables; explicitly protected anchors/entities; and fenced code blocks when code integrity is promised. These checks are conservative and can reject harmless edits. They do not establish general semantic equivalence or factual truth. A trusted adapter must explicitly identify important entities and provenance facts; this module does not infer them from assistant history.

When requested, JSON checks reject invalid syntax, duplicate keys, nonfinite constants, and structural changes. `json_schema` validates both representations against a strict subset: type, properties, required, additionalProperties, items, enum, const, numeric bounds, array length, and string length. Malformed schemas and unsupported keywords fail closed. `preserve_json_schema=True` treats the representations themselves as schemas and requires valid supported schemas and exact parsed equality. Arbitrary JSON Schema dialects are not claimed to be supported.

Unchanged valid text can PASS without a semantic plugin. Changed text with intact deterministic checks remains UNKNOWN until a trusted `SemanticEvaluator` returns a typed `SemanticCheck`. Its summary uses fixed enums, never free text; cosine similarity alone is not an accepted result. Deterministic failures skip the semantic plugin and cannot be overridden. Plugin exceptions or invalid plugin results become UNKNOWN with EVALUATOR_ERROR, without exposing their exception messages. Plugins are trusted synchronous local code and must obey the same no-retention, no-logging, and no-transmission requirements.

`ProvenanceFact` represents a caller-owned, ephemeral important value with an opaque UUID4 fact ID and source reference, source type, verification status, confidence, and optional grounding. Its raw value is excluded from repr; no serialization or persistence API is provided. All source types default to UNVERIFIED. MODEL_OUTPUT can be VERIFIED only with exact-value, independently verified `GroundingEvidence` from USER/TOOL/RETRIEVAL/SYSTEM, and its confidence cannot exceed that evidence. Evidence verification is a trusted adapter responsibility; the module does not independently prove facts. Optimization must preserve important facts, attribution, references, verification status, confidence, and grounding exactly. It cannot promote unsupported model statements, introduce important facts, or drop them. Provenance objects are content-bearing and must never be exported as telemetry.

`resolve_evaluation` accepts metadata only and requires current destination-route permission. PASS at the policy confidence floor permits optimization only with currently allowed privacy and routes. FAIL, WARN, UNKNOWN, and below-floor confidence withhold the optimized representation. EVALUATOR_ERROR uses EVALUATOR_FAILED; other quality rejection uses QUALITY_BELOW_FLOOR. It delegates to the existing `fallback_decision`: RAW_FORWARD requires allowed current privacy, original-route permission, policy permission, and original capacity; otherwise STOP. Privacy UNKNOWN/BLOCKED and forbidden destinations always STOP. The frozen planner/privacy/fallback semantics are unchanged, and this gate performs no forwarding itself. Telemetry integration may export only `evaluation.status` through `TelemetryObservation.evaluator_result`, never raw evaluation inputs or provenance.

## Planner-selected strategy execution

The seven implementations in `siriusx_optimizer.strategies` share `estimate`, `validate_preconditions`, and `execute`. `estimate` accepts the existing metadata contracts and explicit `StrategyProjection`; it does not inspect a prompt or fabricate savings/quality. `plan_request` remains the only selector. Execution requires an `ExecutionContext` with its decision, matching request features, current policy/pricing/capabilities, and explicit current destination-route permission. Selected economic metadata must match a normalized considered estimate. Privacy, bypass, request opt-in, quality, high-stakes restrictions, margins, expected latency, chunk permissions, payload structure, and route identity are rechecked before hooks run.

```python
from siriusx_optimizer import FallbackController
from siriusx_optimizer.strategies import (
    ChunkPermissions, DeduplicateStrategy, ExecutionContext,
)

implementation = DeduplicateStrategy()  # Use only after planner selects DEDUPLICATE.
context = ExecutionContext(
    decision=decision, features=features, pricing=pricing,
    capabilities=capabilities, policy=policy,
    destination_route_allowed=current_destination_permission,
    chunk_permissions=ChunkPermissions(deduplicate_indices=frozenset({1})),
)
execution = implementation.execute(incoming_request, context)
# Evaluate the exact transformed representation, including protected provenance,
# before supplying evaluation to the controller. On failure, evaluation is omitted.
gate = FallbackController().handle_execution(
    execution, current_features, pricing, capabilities, policy,
    destination_route_allowed=current_destination_permission,
    evaluation=evaluation if execution.success else None,
)
```

`ChunkPermissions` comes from a trusted adapter and uses original retrieved-document indices. All permission sets default to empty; protected indices override them. Chunk protection flags must be booleans. Strategies never infer removal authority from similarities or token counts. The initial transformation surfaces are deliberately small:

- `NoOpStrategy` returns the original object, nested arrays, and field order untouched when its preconditions pass.
- `CacheAlignStrategy` preserves an already reusable prefix. Otherwise an optional adapter may authorize only top-level field ordering; values and chat order remain identical. Without an adapter it returns the original request. It does not claim this alone creates a cache hit.
- `DeduplicateStrategy` removes only explicitly authorized, nonempty, exactly equal whole retrieved-document dictionaries. Different sources, citations, metadata, whitespace, or casing prevent deduplication. Repeated chat messages are preserved.
- `PruneContextStrategy` removes only whole authorized retrieved chunks also marked `relevant: false`. It never deletes individual tokens or infers relevance. Protected/static/required chunks and chunks carrying provenance or protected-anchor metadata remain intact.
- `NativeCompactionStrategy` requires both provider capability and a supported adapter hook. Hooks return a normalized request and cannot alter system instructions, static leading messages, examples, tools, the current user turn, protected chunks, or route identity. Unsupported wire formats require a separate adapter; no native compaction is simulated by this package.
- `SemanticCompressionStrategy` accepts a local `Compressor` protocol and compresses only authorized, unprotected chunks one-to-one. Source metadata and all other request fields remain intact. `IdentityCompressor` is an honest no-change stub for development. Invalid output or plugin exceptions return COMPRESSOR_FAILED; no paid client is included.
- `ModelRouteStrategy` changes only model/provider identity. Current policy and request must allow routing. Tool use, vision, streaming, structured output, context capacity, and requested output limits are checked against destination configuration. Features absent from the registry, such as audio or reasoning options, conservatively block routing. Current prices and measured/estimated destination token count must still produce positive savings meeting margins, including quality loss and overhead. The original model's cache discount is not inherited by a new route.

Hooks receive detached JSON-like copies, so failures and mutations cannot modify caller-owned input. Static content and protected chunks are checked independently after transformation. Actual execution time must fit the added-latency limit for optimizations. `StrategyExecutionResult` contains the raw transformed request only on success, measured latency, fixed enum warnings, and metadata-only `ExecutionDiagnostics`. It has no serialization API, excludes raw content from repr, and must never be written to telemetry. Success means a transformation was produced, not that it is safe to send.

`actual_input_tokens` is `None` unless a trusted provider-aware `RequestTokenCounter` reports an exact whole-request count, including framing. The default structural counter reports `estimated_input_tokens`, confidence, and `tokenizer_exact=False` in diagnostics; an exact text tokenizer alone cannot establish an exact request total. Counter failures and capacity violations withhold output. There are no content hashes, embeddings, logs, retained request state, or disk writes. Caller-owned outputs are ephemeral; custom counters, compressors, and adapters are trusted code and must themselves avoid retention, logging, and transmission.

Strategies return failure without choosing fallback or forwarding anything. `FallbackController.handle_execution` maps fixed failure reasons into the existing frozen fallback rules and rechecks current route/privacy metadata. Successful execution without a separately supplied evaluation is UNKNOWN and cannot authorize optimized use. FAIL/WARN/UNKNOWN, evaluator failure, or confidence below the floor also withhold it. Raw forwarding requires original-route privacy and policy permission; otherwise STOP. Forbidden destinations and privacy blocks always STOP. Production execution and correspondence between the supplied evaluation and exact transformed output remain the caller's responsibility.

## FastAPI chat-completions gateway

Install development dependencies with `python -m pip install -e ".[gateway,test]"`. `gateway.app.create_app` builds a FastAPI application exposing `POST /v1/chat/completions`. Configure `GatewayProviders` with an existing `ProviderRegistry`, fixed `ProviderRoute` endpoints, a trusted `SecurityPolicy` or `SecurityGuard`, and a `PlannerPolicy`. The exported default `gateway.app:app` has no provider routes and privacy UNKNOWN, so it fails closed. Importing it makes no network calls.

```python
from siriusx_optimizer.gateway.app import create_app
from siriusx_optimizer.gateway.pipeline import GatewayPipeline
from siriusx_optimizer.gateway.providers import GatewayProviders, ProviderRoute
from siriusx_optimizer.gateway.security import SecurityPolicy
from siriusx_optimizer import PrivacyStatus

# Register trusted pricing and capabilities in registry beforehand.
# No example Internet prices are supplied as defaults.
providers = GatewayProviders(registry, (
    ProviderRoute(provider="configured-provider", model="configured-model",
                  endpoint="https://configured-provider.example/v1/chat/completions"),
))
security = SecurityPolicy(
    privacy_status=PrivacyStatus.ALLOWED,
    allowed_routes=frozenset({("configured-provider", "configured-model")}),
)
pipeline = GatewayPipeline(providers, security, customer_policy)
app = create_app(pipeline)
```

Save trusted configuration in a module such as `configured_gateway.py` and run `uvicorn configured_gateway:app --no-access-log`. Keep request/response body capture disabled in server middleware and reverse proxies. Gateway code does not log bodies, prompts, outputs, authorization, cookies, or stack traces; it also disables httpx/httpcore transport logging, whose debug output can contain headers. There is no automatic telemetry export from this initial gateway.

The API accepts a JSON object with a configured model, a messages array, and an optional boolean stream field. Tools, temperature, response_format, tool calls, and arbitrary compatible provider extensions are preserved. NO_OP, bypass, and raw fallback preserve the original UTF-8 JSON bytes, including formatting and field order. Transformations preserve every field outside the chosen strategy's explicitly allowed surface. Unsupported message structures, invalid UTF-8/JSON, duplicate JSON keys, nonfinite JSON values, and malformed core fields return a fixed 400 error without forwarding. Body limits default to 8 MiB incoming and 16 MiB for buffered nonstream responses.

Authorization must be a single Bearer header. It remains only in the active request and request-scoped outbound httpx exchange; it never enters analyzer/planner/evaluator inputs, route configuration, diagnostics, logs, or error messages. It is removed from the outbound request during cleanup. Per-request clients clear their cookie jars and close after use, preventing credentials or cookies from crossing requests. Only authorization and fixed content negotiation headers are forwarded; inbound cookies and gateway bypass headers are excluded. Upstream Set-Cookie, Authorization, Location, and other arbitrary headers are not echoed. Provider endpoints must be fixed HTTPS URLs without userinfo, query parameters, or fragments; explicit loopback HTTP is available for development. Redirects are never followed, environment proxies are disabled, and payload URL extensions never select the gateway destination.

The pipeline enforces security before reading content, resolves configured provider capabilities for ephemeral analysis, looks up configured prices, obtains metadata-only candidate estimates, and invokes the pure planner. Optional local executors and request evaluators receive content only during their calls. Native/semantic adapters have no default paid clients. Candidate estimates default to empty, producing NO_OP; optimization requires explicit configured estimates and authorizations. The conservative evaluator treats intentional model routing and field ordering separately from content, and requires semantic approval for changed content. Native/semantic/quality assumptions are never fabricated.

`X-SiriusX-Bypass: true` skips estimate/executor/evaluator plugins and raw-forwards only after current original-route privacy passes. Header false preserves normal planning. Unknown/blocked privacy, forbidden destinations, policy-service errors, and explicit privacy exceptions STOP. Before every upstream dispatch and raw fallback the pipeline rechecks current privacy and route permission. Cross-provider Bearer forwarding requires separate `SecurityPolicy.credential_routes` permission; model routing within the original provider still requires the destination route allowlist. Optimizer and evaluator failures use the frozen fallback controller semantics. A general application exception returns a sanitized error and never initiates forwarding.

Streaming uses opaque upstream bytes, preserving split UTF-8 code points, split SSE lines, multiple events per chunk, tool-call JSON fragments, CRLF, and compression. There is no SSE/JSON decoding or rewriting and no assumption that a network chunk is an event. The gateway watches disconnects while waiting for upstream headers, reading buffered responses, and relaying streams on all ASGI versions. Disconnects and cancellation close the upstream exchange and prevent replay. Before response headers, provider timeouts return fixed 504 errors and other upstream failures return fixed 502 errors, without provider error bodies. After streaming starts, failure terminates the incomplete response with a fixed stream error; already-delivered fragments remain intact, no DONE event is fabricated, and HTTP status cannot be replaced. Requests are never retried automatically after upstream execution begins.

Gateway tests use only httpx mock transports, synthetic authorization, and synthetic TEST DATA prices. They cover raw/optimized/bypass paths, privacy revocation, explicit privacy exceptions, concurrency and cookie isolation, Unicode and tool calls, malformed/large requests, response limits, SSE fragmentation, compressed byte relay, timeout, cleanup failures, disconnect, and cancellation. The domain-only imports remain independent of the gateway dependencies.

## Context intelligence

`context.build_context_plan` inspects a request in memory and returns a structured, caller-owned `ContextPlan`. Its units classify invariant instructions/static examples, active task state, historical conversation, retrieved/tool evidence, and tool schemas. It identifies literal objectives, hard constraints, pending decisions, branch lifecycle, claims with provenance, and follow-up referents. It neither summarizes the entire conversation nor modifies the request, chooses a strategy, forwards data, or changes the frozen privacy/fallback rules.

```python
from siriusx_optimizer.context import (
    ContextAnnotations, ReferentHint, build_context_plan,
)

request = {"messages": [
    {"role": "user", "content": "Compare insurance for private vehicles in India."},
    {"role": "user", "content": "What about commercial vehicles?"},
]}
# A trusted resolver supplies this hint; raw request flags cannot authorize it.
annotations = ContextAnnotations(referents=(ReferentHint(
    follow_up_message_index=1, antecedent_message_index=0,
    referent="insurance", confidence=0.95,
),))
context = build_context_plan(request, annotations=annotations)
assert context.query_rewrite.rewritten_query is not None
candidate_metadata = context.opportunities.to_dict()
```

The rewrite keeps the original question, supported antecedent, and active constraints verbatim, including numbers, negations, and template variables. Literal support, active scope, and the configured confidence threshold are required. Typed trusted entity mentions can resolve a unique compatible pronoun; multiple entities, conflicting hints, unsupported assistant-only antecedents, and low confidence preserve the original conversation. Built-in linguistic extraction uses conservative English rules; queries containing other scripts preserve context unless a supported trusted resolver supplies sufficient confidence.

`ContextAnnotations` is an explicit trusted adapter boundary. Request-provided verification, lifecycle, entity, and pruning flags never grant authority. Recognizing that a task is resolved does not authorize pruning by itself. Only explicitly scoped closed branches authorized by a trusted adapter contribute safe pruning estimates. Exact duplicate retrieved units require equality of the entire document metadata and explicit duplicate authorization before contributing safe deduplication estimates. Invariant material, schemas, multimodal/tool-call units, active state, literal numeric/negative/template/code anchors, and ledger claims remain protected. All estimates are advisory; they do not establish quality or economic eligibility.

The provenance ledger retains contradictory claims as disputed instead of choosing the newest statement. Independent user/tool/retrieval attribution is distinct from verification. All unannotated claims start unverified; MODEL_OUTPUT becomes verified only when matching verified independent evidence supplies support. A trusted `FactAnnotation` must reference a literal assertion and value present in its source. Unsupported model verification is rejected. The ledger does not become a persistent memory or promote unsupported assistant claims.

`ContextPlan` contains ephemeral text-bearing objective, constraint, claim, and optional rewritten-query fields. Those fields are hidden from repr; the plan has no export API and is refused by telemetry sinks. Keep it within the active request and discard it afterwards. Only `ContextOpportunities` is a derived metadata export contract for constructing strategy projections: pruning/deduplication/compaction token estimates, protected token estimates, tokenizer confidence, and whether full context must be preserved. These counts may overlap and never imply exact whole-request tokenization. The RequestPlanner retains its five metadata-only inputs and all existing economic, privacy, and quality gates. Gateway integration remains explicitly configured through its candidate adapter; this module adds no automatic request rewriting or pruning.

There are no network calls, logs, disk writes, credentials, embeddings, full-content hashes, or shared conversation state in this module. Errors use a fixed message without content-bearing exception chains. Context tests cover pronouns, multiple entities, topic switches, resolved/dead branches, contradictions, assistant hallucination, numeric and negative anchors, long histories, malformed/multimodal requests, Unicode, and privacy boundaries.

## Developer dashboard

Run `node dashboard/serve.mjs` with Node.js 22+ and open `http://127.0.0.1:4173`. The dependency-free frontend shows per-request token usage, selected strategy/reason, target model, before/after costs, net value, latency, cache, quality, and fallback. Aggregate cards, hourly value, and strategy distribution follow the same filters. Request detail explains all cost components and avoids double-counting destroyed cache discounts. Stops do not count as savings; raw fallback overhead reduces net value.

The initial dashboard uses synthetic TEST DATA only, with no production telemetry connection. Exact fixture counts do not change the existing bucketed telemetry schema. Its privacy banner describes metadata held in browser memory; it has no content inspector, credentials, analytics, storage writes, or uploads. Explicit metadata export downloads only validated mock fields. RC1 copies its dependency-free assets into a deterministic production build; no Node server is needed in the runtime container.

Run frontend checks with `node --test dashboard/tests/*.test.mjs`. Optional Playwright browser checks exercise rendering, filtering, request details, exports, privacy, and mobile layouts. See [dashboard/README.md](dashboard/README.md) for definitions, privacy boundaries, and browser-test setup.


## Legacy callback isolation

Custom synchronous callbacks use the shared `PluginSupervisor` through the compatibility dispatcher. Register importable module level functions by `module:function`; methods are supported only when their class is importable and their state fits the closed metadata format. Registration returns an opaque `callback_id`, `callback_kind`, `execution_class`, `isolation_compatible`, and configured timeout. It never includes callback source or request content. Lambdas, closures, local/dynamic functions, arbitrary descriptors, unsupported object state, and unsafe IPC shapes fail with fixed `CALLBACK_NOT_ISOLATABLE` metadata. They never fall back to a caller or preparation thread.

The service uses ephemeral JSON IPC, bounded concurrency and queue depth, cancellation, hard process deadlines, and kill/reap cleanup. `callback_prepare_timeout_ms` bounds callback-value packing and JSON serialization. The gateway prestarts a bounded set of empty one-shot workers during ASGI startup; each worker receives one request and is then terminated and reaped. If a library caller reaches an unstarted supervisor, it requests lazy background warmup and waits only within its callback deadline. `Process.start()` never runs inside the callback request method. Existing privacy checks still run before callbacks and before dispatch; an unavailable or forbidden route stays stopped. The four-thread gateway preparation pool calls only sealed internal orchestration. External synchronous work inside it is supervised. The supported test transport accepts native coroutines with explicit bounded admission and cooperative cancellation; synchronous mock transport handlers are rejected.

Process startup remains a service-startup cost. The ASGI application waits for its bounded warm pool before serving; if it cannot become ready within the fixed startup limit, startup fails closed. When the pool is depleted, requests remain under their configured deadline and follow existing fallback rules. The pre-packaging cross-platform gate passed 1,434 Python and 15 dashboard tests on each OS. See AUDIT.md and the RC manifest for current source, packaged artifact, container and lifecycle verification. No production deployment is part of this release build.

