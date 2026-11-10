# SiriusX developer dashboard

A dependency-free, responsive developer console for observability and proof of value. It uses static HTML, CSS, ES modules, and Node's built-in local development server. RC1's `npm ci && npm run build` creates production assets inside the Python package; the gateway serves them without Node at runtime, exposes the authoritative release version, and provides a synthetic-only `/api/metadata` endpoint. There is no chatbot, account, or live provider connection.

## Run locally

With Node.js 22 or later, from the repository root:

```sh
node dashboard/serve.mjs
```

Open `http://127.0.0.1:4173`. The server binds exclusively to loopback. `SIRIUSX_DASHBOARD_PORT` can change the local port. Use the server instead of opening index.html directly because browsers restrict ES module loading over file URLs.

## Inspect value

- Aggregate cards show net dollars saved, input tokens avoided, optimized and untouched requests, cache hit retention, compressor cost, average signed latency change, fallback rate, evaluator error rate, and privacy stops.
- Hourly net value and strategy distribution follow the active filters.
- The request explorer shows original/sent tokens, selected strategy and reason, target model, expected baseline, total after cost with actual/estimated label, net value, signed latency change, cache status/impact, quality result, and fallback action.
- Click a request ID for the full metadata detail and six-decimal cost breakdown.
- Filters select strategy, outcome, and recent mock-hour windows. Reset filters restores the full fixture population. Export metadata downloads only the validated, filtered mock view model.

All records, tokens, costs, observed labels, models, and IDs are synthetic **TEST DATA**. No price is an authoritative provider default. The same deterministic fixtures drive every chart, table, and metric. Time windows are relative to the latest fixture bucket, not the current clock.

## Metric definitions

Money uses integer microdollars via JavaScript BigInt, preserving exact arithmetic to six decimal places. Display rounding occurs only at formatting.

`after = target + compressor + infrastructure + latency penalty + expected quality loss`

`net saved = expected original cost − after`

Cache discount destroyed is explanatory: target cost already accounts for cached versus uncached usage, so cache loss is never added a second time. Negative net savings are included, including costs incurred by failed compression followed by raw forwarding. Actual-labeled fixture totals represent synthetic observations; estimated totals remain explicitly labeled. The baseline is always an estimate, so this is a counterfactual value estimate rather than a billing reconciliation.

Optimized requests must be sent with an optimization strategy and no fallback. Untouched requests include NO_OP, user bypass, and raw fallbacks. Privacy stops are separate, with unavailable sent usage/after cost represented by null, not a fabricated zero-dollar saving. They are excluded from savings, token avoidance, latency, and cache denominators. Input tokens avoided is the signed sum of original minus sent tokens for sent requests, including any token increases.

Average latency is the signed mean over sent requests with available measurements. Cache hit retention is retained hits divided by originally cache-hit sent requests, not all cache-eligible requests. Fallback rate is raw fallback plus STOP actions divided by all requests in the filtered view. Evaluator failure rate is EVALUATOR_FAILED divided by all requests, and is distinct from an evaluator's quality FAIL. Missing denominators display N/A. Strategy distribution counts selected strategies, including selections that ultimately raw-fallback.

## Privacy boundary

The banner describes the metadata held in memory. The dashboard has no content fields, API key inputs, prompt/response views, embeddings, browser storage writes, uploads, analytics, external fonts, or remote assets. There is no prompt diff inspector in either development or hosted use. Static hosting does not automatically enable any content inspection.

The mock view model intentionally has exact synthetic token counts and a detailed synthetic cost breakdown. It does **not** change the Python TelemetryRecord schema or its frozen privacy semantics. Persisted production telemetry continues to use coarse token/latency buckets. Connecting production telemetry needs a separate content-blind adapter; unavailable exact values must remain bucketed or unknown and must not be reconstructed from bucket midpoints.

The frontend validates an exact field allowlist, fixed enums, a configured fictional model catalog, UUID4 IDs, hour-bucketed timestamps, numeric bounds, and outcome consistency. Unknown fields and nested payloads reject the entire export with a fixed error; they are never sanitized and continued. Dynamic labels are written using textContent, not HTML insertion. The local server serves only six allowlisted assets, rejects uploads and query strings, avoids request/body logging, and supplies no-store and Content Security Policy headers with network connections disabled. Keep equivalent headers if serving the static assets elsewhere; the bundled server is for local development.

## Tests

Run the dependency-free unit, privacy, and HTTP server checks:

```sh
cd dashboard
node --test tests/*.test.mjs
```

Optional real-browser checks use an installed Playwright Chromium runtime:

```sh
node tests/ui.browser.mjs
```

`PLAYWRIGHT_MODULE` may point to an existing Playwright module directory. `DASHBOARD_SCREENSHOT` and `DASHBOARD_MOBILE_SCREENSHOT` optionally save synthetic-only screenshots. The browser checks cover rendering, filters, empty states, dialog interaction, export, no content inputs, no external requests, empty browser storage, and mobile overflow. Nothing downloads browsers automatically. Run the repository's Python suite separately using the root README instructions.
