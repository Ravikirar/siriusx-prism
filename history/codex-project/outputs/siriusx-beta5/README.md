# SiriusX Prism 0.1.0-beta.5 — private beta, free testing

This add-on prepares a maximum five-user invited cohort. It does not deploy or enable public signup. Customer billing is disabled. The operator supplies an allowlist of client UUIDs, enrolls each client's existing verifier-backed bearer token, and passes a separate owner admin token in process memory. The admin token and provider key must be injected at runtime and must never be saved in configuration, source, telemetry or logs.

Each user has an atomic per-user request and reservation record in the shared SQLite spend database: 10 requests/day, $0.03 reserved/day, and $0.10 reserved total. The pre-existing shared $1 lifetime cap and per-request reservations still apply. Global concurrency remains one; rate limits remain four requests/minute per client. Raising limits requires an explicit future release. Reservations are not silently refunded on provider failure.

The user dashboard is `/` and contains only that user's simple request metadata. The owner panel shell is `/beta/admin`; its aggregate data endpoint requires a separate admin bearer token. Neither dashboard stores tokens in the browser. The owner panel's provider spend is **estimated internal cost**, not a provider invoice or a bill to users.

Optimization, privacy, circuit breaker and spend controls retain their qualified defaults. `live_approved` remains off until owner authorization at runtime. Unknown cache selects NO_OP; unavailable worker selects NO_OP; privacy/routing failure stops. No automatic retries are added. Stage 9's live owner smoke remains provider-blocked by direct Gemini HTTP 503. A single normal live smoke may be run only after provider availability is independently normal, without repeated probes.

Actual provider-invoice/usage-export reconciliation is required before any paid release. The Beta.4 local `siriusx-prism-ops` reconciliation tool is retained; offline synthetic evidence is not treated as invoice proof. This package is not a public deployment.
