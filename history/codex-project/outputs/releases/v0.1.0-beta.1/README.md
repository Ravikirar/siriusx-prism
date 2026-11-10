# SiriusX Prism 0.1.0-beta.1 — private pre-flight

This is an isolated operational layer over byte-identical frozen RC1 core source and the pinned RC1 image. RC1 files and release artifacts are untouched. The new container release is **0.1.0-beta.1**; its inherited core package remains **0.1.0-rc.1**. Only NO_OP and exact full-unit DEDUPLICATE exist in the beta operational path. No semantic compression, pruning, model routing, native compaction, public deployment or automatic retries.

**No live beta is approved or running.** Section 29 of the Stage 7 request requires pre-flight preparation followed by an explicit stop before the 100-request live beta. Initialization and readiness never approve live dispatch. The current historical ledger has reached its approved 145 attempts. Any later beta attempt allocation must be explicitly approved; these controls are prepared, not permission to extend that ledger.

## Initial scope

Only the nine public fictional SMALL/MEDIUM/LARGE × 10/25/40% duplicate templates from the completed economic study are accepted. The operator allowlist assigns template IDs to pseudonymous beta clients. The endpoint takes **exactly** `{"case":"MEDIUM_40","stream":true}`. It rejects arbitrary `messages`, document arrays, extension fields and user content. It is a controlled developer test gateway, not an unrestricted chat service. Development/internal-content adapters require separate review and are not enabled in this release. Medical, financial, confidential legal, credential, private-customer and regulated production content cannot enter this interface.

Each active request constructs a fresh public fixture in memory. Repeated full units include identical source references and explicitly idempotent evidence; no semantic similarity is used. System instructions, original messages, JSON schema, tools, function calls/responses, unique sources, numbers, negations, mandatory constraints and Unicode remain intact. The frozen planner selects the candidate, the frozen executor rechecks its own economics, the deterministic evaluator validates canonical evidence sets and all protected fields, and the frozen fallback controller handles execution/evaluation failures. Worker input/output is metadata only. Unknown or failed integrity withholds the transformed body, including from countTokens.

## Economics and the remaining blocker

Native Gemini countTokens measures the original and, only after quality passes, the exact validated transformed native body. A second reprice uses those actual whole-request counts, full local preparation latency, modelled execution cost and **both token-count reservations** before generation. The planner's internal heuristic structure fields retain their stated confidence; native totals are never falsely presented as exact field-by-field tokenization.

Cache usage was absent in the live staging results. This beta therefore compares the **lowest configured cached original input cost** with **uncached optimized input plus the full output cap**. It credits no counterfactual avoided output cost. Cache discount destruction is already included in that target distribution; it is never added twice. This conservative lower bound precludes optimization at the currently tested 10–40% densities: admitted sizes use NO_OP, and requests above 65,000 native tokens stop before generation. An uncached scenario is available as an explicitly conditional calculation, not a claim about billing. Missing cached/thought fields stay null.

**Economic acceptance is currently blocked by cache uncertainty.** Pre-flight readiness does not imply that 100 economically eligible requests can be collected. Do not lower cache guards, zero unknown accounting, remove diagnostic overhead or redefine pass criteria to get a green beta gate. Obtain reliable provider/cache evidence and approve any policy revision separately. Inception remains functional-only and is not a beta economics source.

For NO_OP, provider gross saving is zero; diagnostic, execution and latency overhead remain negative modelled net value. The dashboard shows negative values. Cost figures are configured models, never invoices. Provider and client SSE timing differ: upstream TTFT records the first visible native text; the client response is bounded and buffered until synthetic output-quality validation finishes. No paired beta TTFT baseline exists yet, so TTFT delta is null.

## Conservative defaults

Measured evidence: the nine staging pairs preserved quality; the largest best case reduced 68,249 to 41,049 native input tokens (39.85%), giving $0.006800 conditional uncached provider gross saving and $0.00000910 warm marginal execution estimate. The large-case Linux dedup benchmark P95 was 24.853 ms. That earlier estimate excluded token-count diagnostic reservations and is not a beta-wide expected return or invoice reconciliation.

All following settings are **policy choices**, not empirical optima. They are in `run/beta_config.json` and validated before serving.

| Setting | Default | Rationale |
|---|---:|---|
| minimum_duplicate_tokens | 2,000 | Avoid very small gains and fixed overhead |
| minimum_duplicate_ratio | 0.15 | Require material full-unit duplication |
| minimum_provider_gross_saving_usd | $0.0005 | Keep marginal savings out |
| minimum_provider_gross_saving_percent | 5% | Require proportional value |
| minimum_modelled_net_saving_usd | $0.00025 | Positive margin after all configured overhead |
| minimum_modelled_net_saving_percent | 3% | Second independent net floor |
| maximum_added_latency_ms | 500 | Conservative full preparation ceiling, including native preflights and worker startup |
| maximum_request_tokens | 65,000 | Keeps original-generation reservation plus two $0.001 count reservations under $0.02; larger calibrated cases are intentionally outside this cap |
| maximum_output_tokens | 512 | The calibrated structured-output profile |
| maximum_request_cost_usd | $0.02 | All dispatch reservations for one beta request combined |
| maximum_hourly_provider_spend_usd | $0.10 | Small blast radius |
| maximum_daily_provider_spend_usd | $0.25 | Hard daily stop |
| maximum_total_provider_spend_usd | $1 | Includes historical $0.20914973; remaining maximum $0.79085027 |
| maximum_beta_requests_per_day | 100 | Count all admitted beta requests, including failures |
| requests_per_minute | 4 per client | Gentle provider traffic; no automatic retries |
| concurrency / queue_depth | 1 / 2 | Single service replica and bounded queue |
| maximum pending time | 5 seconds | Structured refusal instead of unlimited waiting |
| worker timeout / pool concurrency / queue | 2 seconds / 1 / 2 | Frozen one-shot killable process supervisor |
| external provider timeout | 30 seconds | Frozen RC1 timeout is unchanged; total beta operation deadline also bounded |
| incoming template body / provider result | 2 KiB / 64 KiB | Bounded active memory; not a raw-content ingestion path |
| latency_penalty_usd_per_second | $0.001 | Explicit nonzero policy valuation; dashboard also shows $0/s |
| configured input / cached input / output rates | $0.25 / $0.025 / $1.50 per million | Existing calibrated profile snapshot, not authoritative defaults for other providers |
| native count reservation | $0.001 per call | Unknown diagnostic billing is reserved and included, never called free |
| modelled execution | $0.000029/s + $0.0000004/request, rounded to 100 ms | Previous warm marginal model; excludes idle/cold-start/network/full gateway TCO |

Native token preflights, authentication, admission wait and one-shot startup may exceed the latency budget and erase net value. Timing starts at authenticated endpoint entry, before token verification, and includes queue/body wait. Returned metadata timing ends at validated provider completion; telemetry fsync and final response serialization are not a measured end-to-end client timing. Warm marginal execution pricing is therefore a declared model, not full gateway TCO. Those are performance/economic limitations, not grounds to hide overhead. The sample target may require multiple days and will stop before the target if daily/total reservations exhaust. No target count overrides any cap.

## Local operator commands

Windows, from this directory:

```powershell
.\beta.ps1 initialize
.\beta.ps1 enroll
.\beta.ps1 serve
```

Enrollment reads a password-manager-generated token with at least 256 bits of entropy through two hidden prompts. It stores only random salt and scrypt verifier; the printed client ID is an opaque UUID. Keep the token in your password manager. Serving asks for the dedicated Gemini key through a hidden prompt (or consumes and removes a process-only `GEMINI_API_KEY`). No secret appears in args, config, HTML, telemetry or log files. The Windows initializer restricts NTFS state access to the current operator and SYSTEM. POSIX files use directory mode 0700 and file mode 0600. Do not run multiple replicas against this operational layer; rate/queue admission is process-local, and SQLite reservations are cross-process atomic.

Serving binds **127.0.0.1:8191**. The dashboard retains an access token only for the immediate authenticated fetch, then clears its password field; no browser local/session storage, cookies, token URL or prompt diff inspector. `/beta/metadata` requires auth and filters rows to that client. Public loopback readiness/static scaffolding contains no retained customer data.

The prepared `approve-live` command is intentionally separate and must **not be run before explicit approval** of the live workload/attempt allocation. Default `live_approved=false` prevents every countTokens and generation dispatch. Readiness and starting the app make zero provider calls.

One-command immediate rollback, without rebuilding:

```powershell
.\beta.ps1 rollback
```

Every newly admitted request becomes NO_OP. Every dispatch rereads privacy/route/shutdown flags. A request preparing dedup rechecks the optimization flag immediately before generation and uses the original if rollback completed; the full original upper cost was already reserved. Already dispatched requests cannot be unsent. Auth, size/rate/cost limits remain active.

Full dispatch shutdown and credential cleanup:

```powershell
.\beta.ps1 shutdown
```

Then stop the serve terminal (Ctrl+C) to close provider connections, clear the in-process key and terminate supervised workers. In containers also run `docker compose -f compose.beta.yaml down`. Revoke one client with `beta.ps1 revoke -Client <opaque-UUID>`.

## Container

`Dockerfile.beta` extends the exact frozen image digest; it adds only the operational package and beta metadata dashboard. The closed build context is `../releases/v0.1.0-beta.1/container` (never the directory with operator state). Compose publishes only 127.0.0.1, uses UID 10001, read-only root, cap-drop ALL, no-new-privileges, 1 CPU/512 MiB/64 PIDs, a bounded tmpfs, no persistent container logs and no restart policy. The named state volume inherits ownership of the existing UID-10001 `/var/lib/siriusx` directory. Choose **one** deployment/state ledger; do not simultaneously run Windows and container instances or legacy staging launchers against this spending allocation.

```sh
docker compose -f compose.beta.yaml run --rm beta python -m siriusx_beta.cli initialize --state /var/lib/siriusx
docker compose -f compose.beta.yaml run --rm beta python -m siriusx_beta.cli enroll --state /var/lib/siriusx
docker compose -f compose.beta.yaml run --service-ports beta
```

Use the hidden prompt only; do not place the API key in Compose environment fields or `docker run -e` arguments (Docker would retain those in container configuration). Roll back a running container with `docker compose -f compose.beta.yaml exec beta python -m siriusx_beta.cli rollback --state /var/lib/siriusx`; use the corresponding `shutdown` command and then `down` for full shutdown. The immutable parent ledger is mounted read-only and checked against its pre-flight hash before every dispatch. Changed historical spend fails closed. The pre-flight container tests use `--network none` and mock transports.

## Frozen beta success criteria

The gate requires **100 eligible live requests**; the discretionary “enough evidence” exception is not used here. Eligibility means privacy and quality PASS plus cache-conservative positive net value, both floors and full latency ceiling. Also require zero privacy/tool violations/known silent quality failures/secret incidents, no P0/P1 defects, positive aggregate provider gross and modelled net at the configured nonzero latency valuation, P95 overhead ≤500 ms, spend within every cap and verified frozen fallbacks/rollback. A violation or unexpected accounting/quality/provider event stops the beta; do not chase a sample target.

Failure injection covers timeout, 429, 500, invalid credentials, disconnect, interrupted SSE, optimizer/evaluator exceptions, worker timeout/crash/saturation and spend exhaustion. Tests use only TEST DATA secrets, configured mock prices and MockTransport, never paid APIs. Report percentiles with the nearest-rank method; size cohorts are <8192 / 8192–32767 / 32768–65535 / ≥65536 native tokens, density <5% / 5–15% / 15–30% / >30%. Do not infer break-even boundaries beyond live observed cohorts. Internal prior best-case evidence must remain separate from beta aggregates.
