# SiriusX Prism 0.1.0-beta.3 — owner-local release

**Owner request gateway: ready for an explicitly enabled local live smoke.**
No real provider request or public deployment was made for this release.

| Gate | Result |
| --- | --- |
| Normal endpoint | `POST http://127.0.0.1:8192/v1/chat/completions` |
| SYN-only restriction | Removed from the new Beta.3 route |
| Short arbitrary prompt | NO_OP; exact Gemini adapter-body parity |
| Eligible exact duplicate prompt | DEDUPLICATE after planner, count, cache, economics, worker, integrity and latency gates |
| Privacy/forbidden route | STOP before provider count or generation |
| Cache UNKNOWN | NO_OP |
| Worker unavailable | NO_OP |
| Spend/circuit controls | Retained Beta.2 shared ledger, $1 cap, reservations, breaker, no retries |
| Default dispatch | OFF (`live_approved=false`) |
| Python | 2,638 passed; 0 failed |
| Focused safety | 160 passed; 0 failed |
| Frontend | 44 passed; 0 failed |
| mypy / Ruff / secret scan | PASS / PASS / PASS |
| Installed wheel startup, mocked arbitrary request, shutdown and rollback | PASS |
| RC1 / Beta.2 | Pinned source and artifact hashes unchanged |
| Provider calls | 0 |

The RC1 Python suite passed 1,475 cases in the normal sandbox. Its one Windows
process-command-line inspection could not read CIM metadata there; that exact
test passed separately with process-inspection permission. The failed sandbox
run and the one-test proof are retained alongside the final gate report. Two
existing frontend suites initially received the wrong Node selector; their
repository `npm test` commands each passed 16 tests. No Python suite was
rerun to correct that harness invocation.

The owner endpoint accepts the supported Chat Completions text, tool-schema,
structured-output, and retrieved-document fields. Unsupported structures are
rejected before provider dispatch. NO_OP forwards the exact native adapter
output of the original request. Streaming buffers the provider response until
validation completes, then emits a complete SSE event. Only exact duplicate
retrieved documents may be removed; prompts, system instructions, tool schemas,
and hard constraints are never rewritten by that strategy.

The wheel and source archive are in `dist/`. `RELEASE_IDENTITY.json` binds
their hashes to the final gate. The installed-wheel smoke uses a fake provider
and isolated test state. A dedicated runtime credential and explicit owner
live approval are still required for a real Stage 9 smoke; this report does
not authorize provider traffic by itself.
