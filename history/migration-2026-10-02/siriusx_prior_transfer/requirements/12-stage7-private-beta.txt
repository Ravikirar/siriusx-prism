Continue the existing SiriusX Prism project.

STAGE 7: CONTROLLED PRIVATE BETA

DO NOT MODIFY FROZEN RC1 IN PLACE.
DO NOT enable semantic compression.
DO NOT enable model routing.
DO NOT enable unverified cache-economics claims.
DO NOT deploy publicly.
DO NOT weaken privacy, quality, fallback, economic, or isolation semantics.

CURRENT VERIFIED STATUS

SiriusX Prism RC1:
- frozen
- security-cleared
- packaged
- cross-platform validated
- functional staging passed
- real-provider parity passed

Gemini economic calibration:
PASSED

Deterministic deduplication:
PASSED on all nine tested pairs

Best measured case:
- original input: 68,249 tokens
- optimized input: 41,049 tokens
- token reduction: 39.85%
- verified provider gross saving: $0.006800/request
- verified provider gross saving percentage: 39.68%
- modelled SiriusX execution cost: $0.00000910
- modelled net saving at $0/second latency valuation:
  $0.00679090
- modelled net saving percentage:
  39.63%
- quality/integrity: PASS

IMPORTANT LIMITATIONS

- 39.68% is a best measured case, NOT a universal savings claim.
- Actual billing reconciliation is not yet verified.
- Cache economics remain unverified.
- Higher latency valuations can make an optimization economically negative.
- Inception is functionally validated but unsuitable for economic calibration because of unstable usage accounting.
- Gemini is currently the calibrated economic provider.

MISSION

Prepare and run a CONTROLLED PRIVATE BETA of SiriusX Prism using only the optimization strategy that has been economically and functionally validated:

DETERMINISTIC DEDUPLICATION

All other lossy or economically unverified strategies remain disabled.

==================================================
1. VERSIONING
==================================================

Do not modify 0.1.0-rc.1 artifacts.

Create a private-beta release candidate based on the frozen RC1 source:

0.1.0-beta.1

Only make changes necessary for:

- beta configuration
- operational controls
- telemetry
- rollback
- beta dashboard
- rate/cost limits
- beta evaluation

If a runtime product defect is discovered:
STOP and document it before modifying core behavior.

==================================================
2. PRIVATE BETA DEPLOYMENT MODE
==================================================

Create a dedicated private-beta configuration.

The service must be:

- private/local-network only by default
- NOT internet-public by default
- protected by authentication
- low concurrency
- bounded worker pool
- bounded queue
- bounded spend
- bounded request size
- metadata-only telemetry

Prefer deployment options in this order:

1. local/self-hosted private environment
2. private staging VM/container
3. private authenticated network endpoint

Do not expose SiriusX anonymously to the internet.

==================================================
3. PROVIDER CONFIGURATION
==================================================

PRIMARY ECONOMIC PROVIDER:

Gemini

Use the exact model/profile that passed calibration unless there is a documented reason to change it.

INCEPTION:

retain as functionally validated only.

Do not use Inception for economic savings calculations.

Provider credentials must:

- come from hidden environment/secret input
- never appear in logs
- never appear in telemetry
- never appear in process args
- never appear in dashboard HTML
- never be persisted by SiriusX

==================================================
4. ENABLED STRATEGIES
==================================================

ENABLE:

- NO_OP
- DETERMINISTIC_DEDUPLICATE

OPTIONALLY:
- existing safe cache-preservation behavior that does not require an economic claim

DISABLE:

- semantic compression
- lossy pruning
- model routing
- unverified native compaction
- speculative context rewriting
- any strategy without completed economic + quality validation

==================================================
5. DEDUPLICATION POLICY
==================================================

Only remove:

- exact duplicates
- conservatively provable duplicate context units

Never remove content merely because it appears semantically similar.

Protect:

- system instructions
- user instructions
- numerical constraints
- dates
- IDs
- negations
- mandatory requirements
- tool schemas
- tool calls
- tool responses
- JSON schema
- structured output requirements
- source provenance
- unique retrieved evidence

If integrity cannot be proven:

NO_OP.

==================================================
6. ECONOMIC DECISION RULE
==================================================

The beta must NOT optimize just because duplicates exist.

For every candidate request:

calculate:

baseline_provider_cost

optimized_provider_cost

provider_gross_saving

estimated_SiriusX_execution_cost

latency_delta

configured_latency_penalty

expected_net_saving

Optimization is eligible only if:

quality/integrity hard gates PASS

AND

expected_net_saving >= configured minimum

AND

latency <= configured limit

AND

privacy permits the route

AND

strategy is enabled

Otherwise:

NO_OP.

==================================================
7. CONSERVATIVE BETA THRESHOLDS
==================================================

Introduce explicit beta configuration for:

minimum_duplicate_tokens

minimum_duplicate_ratio

minimum_provider_gross_saving_usd

minimum_provider_gross_saving_percent

minimum_modelled_net_saving_usd

minimum_modelled_net_saving_percent

maximum_added_latency_ms

maximum_request_tokens

maximum_output_tokens

maximum_request_cost_usd

maximum_daily_provider_spend_usd

maximum_beta_requests_per_day

Set conservative defaults.

Do not select arbitrary defaults without documenting them.

Use the existing economic proof to propose values, but separate:

MEASURED EVIDENCE

from

POLICY CHOICE

==================================================
8. LATENCY POLICY
==================================================

Because economic value depends on latency valuation:

support a configurable:

latency_penalty_usd_per_second

Default beta dashboard should show savings under:

$0 / added second

AND at least one conservative nonzero latency valuation.

Do not hide cases where latency makes net savings negative.

If the configured policy makes expected net saving negative:

NO_OP.

==================================================
9. BETA WORKLOAD POLICY
==================================================

Initially permit only:

- synthetic workloads
- development workloads
- non-sensitive internal workloads

DO NOT begin with:

- medical records
- financial records
- legal confidential documents
- credentials
- private customer datasets
- regulated production data

The beta must support an operator allowlist.

==================================================
10. BETA AUTHENTICATION
==================================================

Add private-beta authentication if not already present.

Use:

- generated beta access tokens
OR
- another existing secure local authentication mechanism

Requirements:

- beta auth secrets are hashed/stored safely where applicable
- no token in query strings
- no auth secret in telemetry
- easy token revocation
- rate limits per beta client

Do not build a large account-management system.

==================================================
11. SPENDING CIRCUIT BREAKER
==================================================

Implement a hard provider-spend circuit breaker.

Track estimated/reserved provider spend before dispatch.

Required controls:

per-request ceiling
hourly ceiling
daily ceiling
total beta ceiling

If the next request could exceed a hard ceiling:

DO NOT SEND IT.

Return:

BETA_SPEND_LIMIT_REACHED

Do not rely only on provider billing dashboards.

==================================================
12. REQUEST RATE LIMITS
==================================================

Introduce conservative beta limits:

- requests per minute
- concurrent requests
- queue depth
- maximum pending time

No unlimited queues.

On saturation:

return structured capacity error

and preserve privacy/fallback semantics.

==================================================
13. TELEMETRY
==================================================

Private-beta telemetry remains CONTENT-BLIND.

For each request store only approved derived metadata:

request ID
timestamp bucket
client ID/pseudonymous beta ID
provider
model
strategy
reason code
input tokens before
input tokens after
duplicate tokens removed
duplicate ratio
provider cost before
provider cost after
provider gross saving
estimated SiriusX execution cost
modelled net saving
modelled saving %
transform latency
provider TTFT
total latency
quality status
fallback action
error category

Do NOT persist:

prompts
responses
documents
API keys
Authorization headers
embeddings
tool payloads
raw user content

==================================================
14. BETA DASHBOARD
==================================================

Extend the existing metadata dashboard for private beta.

Show:

REQUESTS
- total
- optimized
- NO_OP
- blocked
- failed

TOKENS
- original input
- forwarded input
- duplicate tokens removed
- weighted reduction %

ECONOMICS
- provider gross saving
- estimated SiriusX execution cost
- modelled net saving
- saving per request
- saving percentage

LATENCY
- median added latency
- P95 added latency
- TTFT delta

QUALITY
- PASS
- WARN
- FAIL
- fallback counts

STRATEGY
- DEDUPLICATE
- NO_OP

Do not display raw prompt or response content.

==================================================
15. SHOW BEST/WORST CASES CAREFULLY
==================================================

Dashboard may show:

best measured saving
median saving
P95 latency
worst accepted saving

But label them clearly.

Do not turn the best 39.68% result into an overall average.

==================================================
16. QUALITY GATE
==================================================

Every optimized request must pass existing integrity checks BEFORE provider dispatch where possible, and any required post-transform checks.

Required checks include:

- numeric integrity
- negation integrity
- constraint integrity
- template-variable integrity
- JSON/schema integrity
- tool-chain integrity
- provenance integrity
- protected-anchor integrity

If FAIL:

do not forward transformed request.

Use frozen fallback rules.

==================================================
17. POST-EXECUTION ECONOMIC REVALIDATION
==================================================

Retain the existing mandatory post-transform re-pricing.

After deduplication:

measure actual transformed tokens

recalculate provider cost

recalculate execution cost

recalculate latency impact

recalculate net value

If the transformed request is no longer economically worthwhile:

do not send optimized request.

Use NO_OP/raw original only if route is permitted.

==================================================
18. BETA SAMPLE SIZE
==================================================

Initial private beta target:

at least 100 eligible requests

but stop early if:

- privacy violation occurs
- quality regression occurs
- tool integrity failure occurs
- economic calculations diverge materially
- unexpected provider behavior appears
- P0/P1 defect is found

Do not chase the target number if safety is uncertain.

==================================================
19. BETA COHORTS
==================================================

Classify workloads into coarse derived categories:

- small
- medium
- large
- very large

and duplicate density:

- <5%
- 5–15%
- 15–30%
- >30%

Do not store content to classify them.

Report savings by cohort.

This will tell us where SiriusX creates real value.

==================================================
20. BETA SUCCESS METRICS
==================================================

Primary:

- quality/integrity failure rate
- privacy failure rate
- provider gross saving
- modelled net saving
- added latency
- optimization acceptance rate
- fallback rate

Secondary:

- token reduction
- duplicate-density distribution
- strategy-selection accuracy
- spend
- provider error rate

==================================================
21. PRIVATE BETA PASS CRITERIA
==================================================

Initial proposed gate:

- 0 privacy violations
- 0 tool-chain integrity violations
- 0 known silent quality failures
- no P0/P1 defect
- at least 100 eligible requests OR enough evidence to characterize behavior
- positive aggregate provider gross saving
- positive aggregate modelled net saving under the configured beta latency policy
- P95 added optimizer latency within configured limit
- no secret leakage
- spend within hard cap
- fallback semantics remain correct

Do not silently redefine criteria after seeing results.

==================================================
22. AGGREGATE ECONOMICS
==================================================

Calculate:

total_baseline_provider_cost

total_optimized_provider_cost

total_provider_gross_saving

total_SiriusX_execution_cost

aggregate_modelled_net_saving

aggregate_modelled_net_saving_percent

Also report:

median saving per optimized request

P10
P50
P90

percentage of requests for which optimization was rejected because:

- too few duplicates
- savings below threshold
- latency too high
- quality uncertainty
- policy restriction

==================================================
23. BREAK-EVEN ANALYSIS
==================================================

At the end of beta calculate:

minimum request size where dedupe tends to become worthwhile

minimum duplicate density where dedupe tends to become worthwhile

break-even execution cost

break-even latency valuation

Do not generalize beyond observed beta data.

==================================================
24. FAILURE INJECTION
==================================================

Before real beta workload:

rerun controlled failure tests for:

- provider timeout
- provider 429
- provider 500
- invalid credentials
- network disconnect
- stream interruption
- optimizer exception
- evaluator exception
- worker timeout
- worker crash
- worker saturation
- spending cap reached

Verify no privacy or fallback regression.

==================================================
25. ROLLBACK
==================================================

Implement one-command rollback to:

NO_OP ONLY

without rebuilding the container.

Example:

SIRIUSX_OPTIMIZATION_ENABLED=false

This must immediately disable deduplication while preserving gateway functionality.

Also support complete beta shutdown.

Document rollback procedure.

==================================================
26. BETA REPORT
==================================================

Create:

PRIVATE_BETA_REPORT_0.1.0-beta.1.md

Report:

Requests attempted:
Eligible requests:
Optimized:
NO_OP:
Fallbacks:
Failures:

Original input tokens:
Forwarded input tokens:
Total tokens removed:
Weighted token reduction:

Baseline provider cost:
Optimized provider cost:
Provider gross saving:
Provider gross saving %:

SiriusX execution cost:
Modelled net saving:
Modelled net saving %:

Median added latency:
P95 added latency:

Quality PASS:
Quality WARN:
Quality FAIL:

Privacy violations:
Tool-integrity violations:
Secret-leak incidents:

Spend:
Provider errors:

Results by request size:
Results by duplicate density:

Best observed case:
Median observed case:
Worst accepted case:

Break-even duplicate ratio:
Break-even request size:

Known limitations:

==================================================
27. DO NOT CLAIM YET
==================================================

Do not publicly claim:

"40% savings"

or similar.

Until beta completes, use:

"In controlled Gemini testing, SiriusX Prism reduced provider input cost by up to 39.68% in the best tested deterministic-deduplication case while integrity checks passed."

Only use this internally unless explicitly preparing approved marketing material.

==================================================
28. FINAL BETA GATE
==================================================

If private beta meets all predefined criteria:

print exactly:

SIRIUSX PRISM 0.1.0-beta.1
CONTROLLED PRIVATE BETA: PASSED

Then report:

- requests tested
- aggregate provider gross saving
- aggregate modelled net saving
- median saving
- P95 latency overhead
- quality failure rate
- privacy violations
- rollback verification
- total spend
- remaining limitations

Do NOT deploy publicly.

If beta gate fails:

print:

CONTROLLED PRIVATE BETA: BLOCKED

and identify exact blockers.

==================================================
29. BEFORE RUNNING LIVE BETA
==================================================

First complete:

- configuration
- authentication
- spend caps
- rollback
- telemetry
- dashboard
- failure injection tests

Then STOP and show me:

PRIVATE BETA PRE-FLIGHT: READY

Do not begin the 100-request live beta until I explicitly approve it.