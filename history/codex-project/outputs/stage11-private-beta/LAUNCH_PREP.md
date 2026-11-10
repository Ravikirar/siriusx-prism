# Stage 11 — private user beta launch preparation

Date: 2026-09-29. **SiriusX Prism 0.1.0-beta.5** is packaged for a free, invite-only cohort. No public deployment, public signup, customer billing, provider call, or API-key request occurred in this stage. Stage 10's Beta.4 source pin was verified unchanged; earlier RC1, Beta.2 and Beta.3 pins remain frozen.

| Requested outcome | Result |
| --- | --- |
| Private users supported | Up to **5** allowlisted UUID identities; target cohort 3–5. Non-allowlisted clients are denied. |
| Public signup | **NO** |
| Paid billing | **DISABLED** — private beta is free testing. |
| User isolation | **PASS** — verifier-backed bearer identity, allowlist, and per-user HTTP metadata scope. |
| Spend isolation | **PASS** — atomic per-user reservations in a client-keyed SQLite ledger alongside unchanged shared limits. Default 10 requests/day, $0.03 reserved/day, $0.10 reserved total per user; the shared $1 lifetime ceiling and $0.02/request cap remain. Provider failures retain reservations. |
| Admin dashboard | **PASS** — separate in-memory owner token protects aggregate data. Active users, requests, NO_OP, optimized, STOP, provider failures, estimated spend/savings, latency, quality incidents, breaker events, and per-user caps are visible. |
| User dashboard | **PASS** — only that user's request time, strategy, token counts/savings, estimated provider saving, and optimization latency. |
| Telemetry privacy | **PASS** — no prompt, completion, provider key, admin token, or Authorization header in retained journals or dashboard data. |
| Free-beta controls | **PASS** — optimization/privacy/spend/breaker defaults retained; live dispatch remains off until owner enables it. UNKNOWN cache and unavailable worker remain NO_OP; privacy/routing failures STOP. No automatic retries. |
| Provider reconciliation | **READY as an offline pipeline; real invoice unverified.** The existing local reconciliation tool compares complete usage receipts with a provider daily export. No estimate is a customer invoice. Charging users remains prohibited until an actual provider invoice is reconciled. |
| Stage 9 normal live smoke | **PROVIDER-BLOCKED.** The last direct Gemini diagnostic returned HTTP 503. No new provider probe was made. Run one normal owner request only after independent evidence of restored provider availability. |

The targeted release gate passed **14 Python tests, 0 failed** and **2 frontend tests, 0 failed**. Mypy: 0 errors. Ruff: 0 findings. Secret scan: PASS. Source/sdist/wheel build, wheel install and three-user packaged gateway smoke: PASS, with zero real provider calls. Evidence: `outputs/releases/v0.1.0-beta.5/gate/RESULT.json`; release hashes: `outputs/releases/v0.1.0-beta.5/RELEASE_IDENTITY.json`.

The build is prepared, but **invitations have not started**. The owner should first complete the outstanding Stage 9 normal live smoke after provider availability recovers, then explicitly approve any private-user access. The Beta.4 reconciliation runbook remains a prerequisite for any future paid release.
