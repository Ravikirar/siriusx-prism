# Approved tranche 1 — maximum 25 requests

This is an external, manually approved runner. It does not modify frozen RC1, the beta source, the calibrated model or approved policy. It reuses the authenticated local beta app at 127.0.0.1:8191 and its durable state. It generates a one-run high-entropy access token in memory, stores its existing scrypt verifier, and revokes that client on exit.

Run `Run tranche 1.ps1` once. The local dialog requests a current dedicated Gemini key with masked entry; no provider call occurs before entry. A prior pasted credential is not baked into this runner or reused. Canceling the dialog makes no provider calls. No API key is persisted, placed in process arguments or printed.

The predefined 25-request mix cycles the nine original public SMALL/MEDIUM/LARGE × 10/25/40% templates and alternates streaming. Every template already includes Hindi/emoji, numerical and negation constraints, JSON-schema output and tool history; new tool invocation is disabled by the calibrated profile. Templates above the existing 65,000 native-token limit stop before generation. No content is altered to force acceptance.

One request is active at a time, with starts at least 15.25 seconds apart. Each admitted request can cause at most two countTokens calls and one generation (75 provider operations maximum). The unchanged request/hour/day/total spend controls and parent ledger pin apply to every operation. A spend refusal stops the tranche immediately; the runner does not wait around the cap or change it. Under current cache uncertainty, deduplication stays ineligible. Zero optimization is an expected outcome.

The approval applies only to this tranche, not requests 26–100. Re-running after any started run is refused; manual review and fresh authorization are required, with no retries. `request-observations.json` retains only public fixture IDs, native counts, boolean parity/quality checks, timing, fixed status/model IDs, and synthetic-body SHA-256/byte lengths. No prompt/response text is saved. `summary.json` includes reservations, not invoice charges. Existing beta `metadata.jsonl` remains schema-validated.

Any failure or suspicious event stops the runner. On exit it disables optimization, removes live permission, revokes its client, stops its localhost server, closes provider IO and reaps workers. The beta's independent one-command rollback remains `../siriusx-beta/beta.ps1 rollback`; full dispatch stop is `beta.ps1 shutdown`.

The nine offline runner tests are separate from the prior 1,592 pre-flight tests. They use only TEST DATA credentials and mock upstream transports. Live status is in `run.json` when key entry has completed, and `launcher-status.json` if entry or launch stops. The main beta report is updated automatically at tranche completion. Final pass is limited to operational behavior in observed samples; optimization economics remains blocked by cache policy.
