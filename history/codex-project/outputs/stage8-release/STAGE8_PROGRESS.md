# Stage 8 P0 closure — offline progress (not a release approval)

The documented P0 list remains the three items in
`../releases/v0.1.0-beta.2/revision-3/HARDENING_GAPS.md`. Stage 7 is complete.
Frozen RC1 is unchanged; all 99 RC1 source/artifact hashes match its release
identity. All 44 files in the immutable revision-3 source ZIP match its identity.
No deployment or provider request was made during this remediation.

| P0 | Current status | Remaining gate |
|---|---|---|
| 1. Qualified exact dedupe in deployable gateway | Integrated in `../siriusx-beta2/siriusx_beta2/qualified_service.py` using the qualified Stage 7 worker, planner, evaluator, cache/economics and receipt checks. Offline gateway and native-adapter mocks pass. | Build and smoke-test the actual packaged gateway. |
| 2. Green release gate | Historical failures were classified: 23 obsolete source-pin expectations and one retained-ledger test-isolation issue. Their tests now use temporary copies; pinned evidence and append-only ledger are unchanged. Affected tests passed. Release-scope mypy: 0 errors in 29 source files; Ruff: 0 findings. | Run the one final full Python/frontend/safety/static/build gate after every P0 is complete. |
| 3. Target configuration, secret handling and rollback | The qualified CLI requires retained state, the pinned parent ledger, explicit live enablement and a hidden local key prompt; manual rollback and shutdown checks pass offline. The actual retained Windows configuration matches the closed default, its parent pin verifies, the authorization store parses, and the retained $0.42234298 reservation remains below the $1 cap. Live and optimization controls are both disabled. | The credential disclosed in chat has **not** been revoked and replaced, as confirmed by the owner. Validate the final packaged startup and rollback against the target after rotation. Do not reuse that key. |

Targeted evidence: 18 qualified gateway/operator tests passed, including dedupe,
UNKNOWN cache => NO_OP, capacity => NO_OP, privacy/route STOP, negative economics
=> NO_OP, quality fallback, cached-usage STOP, receipt mismatch STOP, Unicode
streaming, provider 503/circuit breaker, native request-body/model parity and
process isolation. The packaging script and new gateway/operator tests also pass
Ruff; the packaging script passes mypy. The 23 checkpoint tests and one ledger test also passed with
isolated fixtures. The prior full-gate result of 2,599 passed / 24 failed is
historical; no replacement full gate has run yet.
An offline scan of the Beta.2 release-source tree found no credential-like
values. It is a source check, not proof that the disclosed provider key was
revoked.

Owner action required for P0 #3: revoke the previously shared Gemini staging
credential in the provider console and create a fresh dedicated credential.
Confirm rotation without sending the replacement key in chat. The launcher is
designed to request the new key locally when live testing is eventually approved.

P1 remains the three documented items: provider-availability operations,
external rate limits/tenant isolation, and billing/observability reconciliation.
P2 remains additional provider/model cache qualification. No P1/P2 scope was
added or reclassified. The next release action is the single final offline gate,
only after credential rotation and remaining P0 validation. Do not deploy.
