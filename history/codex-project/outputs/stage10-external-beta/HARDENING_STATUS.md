# Stage 10 external beta hardening — offline release gate

Date: 2026-09-29. Release: SiriusX Prism 0.1.0-beta.4 private-user beta build. No provider calls, deployment, or API-key access occurred in this stage. Frozen RC1, Beta.2, and Beta.3 source pins remain unchanged (99/99, 38/38, and 13/13 respectively).

The scope is exactly the three P1 and one P2 entries in `outputs/releases/v0.1.0-beta.2/revision-5/HARDENING_GAPS.md`.

| Gap | Verification and disposition |
| --- | --- |
| P1-1: recurring provider 503 operations | **PASS.** The existing no-retry circuit-breaker behavior was exercised in the targeted provider-failure test. `PROVIDER_AVAILABILITY_RUNBOOK.md` documents 503 classification, stop conditions, manual continuation, and spend/receipt handling. No provider timeout or retry policy changed. |
| P1-2: external-account rate limit and tenant isolation | **PASS.** Beta.3 rejected a second enrolled client in the reproduction test. The new Beta.4 overlay admits only an explicit bounded UUID allowlist, retains authenticated per-client admission limits, and restricts HTTP metadata to the authenticated client. Tests cover two isolated clients, one client's 429 without blocking the other, denied non-allowlisted clients, and an installed-wheel gateway smoke with two clients. |
| P1-3: provider billing reconciliation and observability | **PASS for private-user beta build.** Metadata-only billing receipts include prompt, cached-input, output, and reasoning token counts and a labeled estimated provider total. The local operator report exposes aggregate operations metrics and compares an operator-supplied daily invoice with complete usage receipts; missing usage and discrepancies cannot report MATCH. Offline tests use synthetic invoice data. An actual provider invoice still must be reconciled before charging users; estimates are not customer invoices. See `BILLING_OBSERVABILITY.md`. |
| P2-1: more provider/model cache applicability | **Explicitly deferred.** Additional profiles need separate official evidence and accounting calibration. Unqualified cache state remains UNKNOWN and selects NO_OP. See `CACHE_SCOPE.md`. |

Build gaps after this gate: **P0 0; P1 0; P2 1 explicitly deferred; P3 0.** This is a private-user beta artifact, not a public deployment or proof of provider availability. Stage 9 normal live smoke remains blocked by direct provider HTTP 503; Stage 7 live optimized proof remains intact.

One full release regression ran. Python: **2,646 passed, 0 failed**. Focused safety: **168 passed, 0 failed**. All six frontend suites passed with zero failures. Mypy: **0 errors**. Ruff: **0 findings** after correcting seven findings confined to the new overlay. The affected Beta.4 tests then passed **8/8**; the full suites were not rerun. The corrected wheel and source distribution were rebuilt offline, the wheel installed, and the two-client packaged gateway smoke passed. Secret scan: **PASS**. Full gate and targeted repair evidence are in `outputs/releases/v0.1.0-beta.4/gate/RESULT_FINAL.json`; release hashes are in `outputs/releases/v0.1.0-beta.4/RELEASE_IDENTITY.json`. The original Ruff failure and local generated-file ACL diagnostic are retained in the gate directory.

No Gemini calls, no key requests, no automatic retries, and no frozen-release edits occurred. The Beta.4 overlay is not deployed.
