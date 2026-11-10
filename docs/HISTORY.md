# History

How SiriusX Prism got here. The evidence behind every claim is under `history/` (read-only). For full detail, start with `history/codex-project/CHECKPOINT_TRAIL.md` (newest checkpoint first) and `history/migration-2026-10-02/siriusx_prior_transfer/TASK_TRAIL.md`.

## Phase 1 — SiriusX Context Optimizer (Sept 2026, built with Codex)

A general LLM context optimizer, built first as a library and an OpenAI-compatible gateway. It had:
- Decimal-exact cost models, with cache-aware baseline and optimized economics
- a metadata-only planner with frozen fail-closed fallback rules
- strategies for no-op, cache alignment, exact deduplication, conservative pruning, native compaction, semantic compression and model routing
- deterministic integrity evaluation for numbers, negations, constraints, code, schemas and entities
- content-blind telemetry and a metrics dashboard
- adversarial and security QA

It was frozen as **0.1.0-rc.1**, kept in `history/codex-project/outputs/siriusx/` with release evidence in `outputs/releases/v0.1.0-rc.1/`. Today's `vendor/siriusx_optimizer/` comes from this code.

## Phase 2 — Staging against real providers

- **OpenAI** staging was planned, but there was no funded key.
- **Inception (mercury-2.5)** passed its functional checks, but provider accounting was too inconsistent to compute economics. Result: functional PASSED, economics BLOCKED BY PROVIDER ACCOUNTING.
- **Gemini** became the second provider. Its native `countTokens` and usage accounting proved exact, and a deterministic deduplication study passed.

All of this ran under one shared $1 lifetime ledger with no automatic retries. The staging baseline was $0.20914973.

## Phase 3 — Private beta, 0.1.0-beta.1 to beta.12 (late Sept to early Oct 2026)

- **Beta.1–Beta.2:** tranche 1 of controlled beta traffic. Latency and unknown-cache blockers led to offline remediation. Supervised worker processes brought representative P95 optimization latency to 220–376 ms, under the fixed 500 ms limit.
- **Gemini 3.8 Flash profile:** Google's official implicit-cache minimum is 4,096 tokens. Requests below it, with no cache reference, are CACHE_INELIGIBLE; anything else is UNKNOWN and sent as NO_OP.
- **Optimized mini-tranche:**
  - Live matched pairs A and B passed: 3,235 → 988 and 3,235 → 1,095 tokens, a 67.8% input saving, with quality, integrity and streaming PASS.
  - Pair C hit provider HTTP 503s.
- **Six-workload optimized beta**, run in several one-use continuations: two more matched pairs passed (SYN-05 and SYN-08, each about 65.8% reduction). The rest were stopped by provider 503s and the circuit breaker. Reports are in `outputs/siriusx-optimized-beta-*/`.
- **Beta.3–Beta.12:** owner-local apps that gradually fixed real-world failures:
  - upstream timeouts (beta.7)
  - an Inception response-shape mismatch (beta.8–9)
  - an owner daily-cap block (beta.10)
  - the exact-count Gemini economic path (beta.11)
  - a two-provider Tkinter app (beta.12)

## Phase 4 — Migration and reconciliation (Oct–Nov 2026)

- **2 Oct:** the project was archived (`Windows_App_Migration_2026-10-02`) and moved to a new PC.
- **7 Nov:** the work moved from Codex to Claude. A read-only reconciliation found:
  - Two independent spend ledgers, each enforcing the $1 cap separately: $0.42866773 for the beta campaign and $0.41695723 for the owner app, $0.63647523 combined.
  - Beta.12 bundled a stale seed ledger, and its state locator pointed at the old PC.
  - Some owner-app requests had no saved metadata.
- **7–8 Nov:** the public 1.0 rewrite (`siriusx_prism`) was completed, tested offline and reviewed as an interactive demo. The owner's choices:
  - bring-your-own-key
  - a Windows installer linked from siriusxai.com
  - one shared $1 cap on his own copy
  - one live request per provider for the final check

See `docs/DECISIONS.md` for each change and `docs/STATUS.md` for what is open.
