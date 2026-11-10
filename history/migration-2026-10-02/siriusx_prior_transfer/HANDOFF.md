# Current engineering handoff

Project: SiriusX Context Optimizer / SiriusX Prism. Original Windows workspace was `C:\Users\Admin\Documents\Codex\2026-09-26\https-chatgpt-com-share-6ab730e7-0e6c`. It is not a Git checkout. Files, release identities, manifests, test journals and reports carry the trail; do not invent a Git history.

The current task is transfer only. No live calls or source/policy changes were made for export. Frozen sources: `project/outputs/siriusx/` (RC1), `project/outputs/siriusx-beta2/` (operational Beta.2). Release identities are under `project/outputs/releases/`. Preserve both original and release copies.

## Last live checkpoint

The manually authorized continuation under `project/outputs/siriusx-optimized-mini-tranche-resume/` is STOPPED:

| Pair | Original native input | Forwarded input | Removed | Full optimization ms | Result |
|---|---:|---:|---:|---:|---|
| A | 3235 | 988 | 2247 | 115.7846 | Completed; quality/integrity/streaming PASS |
| B | 3235 | 1095 | 2140 | 174.5970 | Completed; quality/integrity/streaming PASS |
| C | 3235 counted | 988 candidate counted | Not dispatched | Not executed | DIRECT HTTP 503; stopped |

Model: gemini-3.8-flash. Pair A nominal 65% uses the previously approved 75% context-unit construction; B uses 70%, C 75%. No new resizing occurred. All qualified originals are <=3300, <4096, with no explicit/stateful cache reference. Cohort cache state is CACHE_INELIGIBLE; cache economics remain UNVERIFIED.

Completed A/B provider input saving at configured rates: $0.00329025, 67.805255% of their baseline input cost. Modeled paired net: $0.00298746840008385479, 34.368345% of the unchanged policy baseline (input plus equal output/thought allowance). These are completed-pair results, not whole-experiment profit or invoice confirmation. Output token counts matched within each pair. Provider latency varied: A request about 4007.99 ms slower, B about 760.39 ms faster. Do not claim general upstream latency improvement.

Combined campaign: six generation attempts, four completions, two completed matched pairs. Maximum remains seven attempts/six planned completions. Original failed A baseline and current failed C baseline are PROVIDER_TRANSIENT_503; root cause unknown. Neither is a SiriusX optimization, quality, cache or economic failure. Both full $0.004395 holds remain, $0.008790 combined. No automatic retries. The durable manual-start tombstone remains. Do not replay/reset either launcher. A fresh C pair requires two attempts; the current remaining one is insufficient. Await new explicit authorization before preparing further traffic or altering the attempt cap.

## Budget and controls

Keep `project/outputs/siriusx-beta/run/spend.sqlite3` and the historical parent `project/outputs/STAGING_BUDGET_LEDGER.json`. Historical parent is pinned at 145 intents / $0.20914973. Current beta ledger has 93 dispatches / $0.16484825. Lifetime conservative reserve is $0.37399798 / $1. Live controls remain `optimization_enabled=false`, `live_approved=false`, `shutdown=true`, privacy/route allowed. Copying/rebuilding must not reset spend history, admissions, revocations, controls or tombstones.

Native countTokens consumes admissions but adds zero inference dollars under the retained corrected same-service accounting. Historical holds are preserved; do not regenerate old fixed-campaign reconciliation against the extended ledger, or refund prior amounts without evidence and authorization.

## Safety and iteration rules

RC1 and operational Beta.2 policy are frozen. No deployment, automatic retries, semantic compression, model routing, lossy pruning, threshold increases or weak UNKNOWN => NO_OP rule. Retain privacy stop/route stop, raw fallback only on allowed original route, quality/integrity, economics, READY-only supervised worker admission, full optimization <=500 ms, original <=3300 AND <4096, >=2000 removals, exact body/model/count binding and durable spend reservation. No raw prompt/output or provider key logs. External callbacks remain supervised. Use metadata only.

FAST BETA MODE: reproduce the current blocker, smallest safe fix, targeted tests, one representative benchmark only when relevant, stop at a passing gate; no repeated full suite or unrelated architecture work. Previously verified latency P95 medium/large/very-large 220.7/308.5/376.3 ms. Do not reopen it without a reproduced regression.

## Evidence and testing

- Latest reports: `project/outputs/OPTIMIZED_MINI_TRANCHE_REPORT.md`, `PRIVATE_BETA_REPORT_0.1.0-beta.1.md`.
- Latest native journals and verification: `project/outputs/siriusx-optimized-mini-tranche-resume/run/`, `POST_RUN_VERIFICATION.json`, `summary.json`, `RESUME_REPORT.md`, `ORIGINAL_EVIDENCE_SHA256.json`.
- Original failed attempt: `project/outputs/siriusx-optimized-mini-tranche/run/` and its unchanged original report.
- Preflight: `project/outputs/siriusx-beta2-final-preflight/`.
- Economics correction: `project/outputs/siriusx-beta2-gemini38-economics-correction/`.
- P1 integrity/latency: `project/outputs/siriusx-beta2-integrity-remediation/`, root `PRIVATE_BETA_REMEDIATION_REPORT.md`.
- Inception remains separate: FUNCTIONAL PASSED / ECONOMIC BLOCKED BY PROVIDER ACCOUNTING.

63 distinct targeted tests passed, zero failed, for the mini-tranche/resume/report changes; 260 preservation checks passed at last verification. No full suite was rerun for metadata-only closure or transfer. Earlier full run: 2066 passed and two failed; both affected tests passed unchanged focused reruns, but the initial failures remain evidence and their root cause is unproven. Do not call that original run clean or the system production-ready. Representative mock optimization 77.03 ms had a disposable SQLite Windows cleanup warning after measurement; preserve it.

Old README READY messages and old Claude handoffs are historical. Read the first section of `project/CLAUDE.md` and this current handoff before taking action. No further traffic is scheduled.
