# SiriusX Prism 0.1.0-beta.11 — economic test

This is a separate owner-local Windows build. It does not alter Beta.10 or
earlier releases. Its Gemini 3.8 Flash route reuses the previously qualified
native count, cache, privacy, integrity, economics, circuit-breaker, and
process-isolated exact deduplication path.

Run the executable from the release directory, enter a current Gemini API key
in its masked field, select **Load economic test example**, and select **Send
one request**. It performs countTokens on the exact original request; if the
planner finds an eligible duplicate candidate it also counts that candidate.
It sends at most one generation and never retries automatically. It may return
NO_OP when any gate fails. The example is new and does not repeat the Stage 7
SYN-02–SYN-09 workload fixtures.

The displayed input cost and savings use the configured standard paid Gemini
rates. They are modeled amounts, not a verified invoice or a claim of general
customer savings. The previous Inception owner route remains NO_OP because its
cache and token accounting are not qualified for economic optimization.

The retained shared $1 lifetime, $0.25 daily, $0.10 hourly, and $0.02
per-request reservation limits remain enforced. The owner-only overlay permits
one owner to use those shared limits without the private-cohort $0.03 daily
limit that blocked the earlier owner UI. Use one SiriusX process at a time
against a local state directory.

Offline verification: four focused tests passed; packaged isolated-worker
self-test passed; secret scan passed; no provider calls during build. Live
Gemini economic verification requires a current credential and provider
availability.
