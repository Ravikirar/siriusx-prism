# SiriusX Prism Beta.2 — focused offline fast-beta cycle

OPTIMIZATION LATENCY GATE: PASSED
OPTIMIZATION BETA: STILL BLOCKED BY CACHE ACCOUNTING

Scope: one representative benchmark under FAST BETA MODE, 100 medium, 100 large and 100 very-large requests. This is a separate offline candidate; operational Beta.2 and RC1 remain unchanged. No deployment or live provider calls. Tranche 2 is not approved.

Small fix: use a minimal Windows spawn entry, then statically preload only the fixed internal integrity worker before READY, before receiving any request data. The original one-shot process supervisor, OS guards, watchdog, IPC limits, callback isolation and all integrity/privacy/quality/economic checks remain unchanged. No process reuse, in-process execution or changed 500 ms limit.

Reproduction: `fast-repro1` retained 36 requests, worst P95 1,192.082 ms. Minimal entry alone (`fast-fixed1`, 300 requests) still failed at 541.475 ms. The final preloaded entry (`fast-preload1`) passed. Every cold, slow and fallback sample is preserved; no trimming or usage normalization. Module imports shifted to bounded empty-worker preparation, not omitted from the supervised lifecycle. Any request waiting for READY still includes that wait in its complete-path timing.

| Workload | P50 ms | P90 | P95 | P99 | Maximum |
|---|---:|---:|---:|---:|---:|
| MEDIUM | 167.273 | 198.304 | 220.710 | 266.552 | 550.878 |
| LARGE | 250.313 | 288.985 | 308.494 | 347.466 | 619.621 |
| VERY_LARGE | 312.302 | 354.305 | 376.310 | 431.047 | 767.628 |

Worst complete pre-provider P95: **376.310 ms**. Conservatively adding durable post-provider telemetry: **378.194 ms**. All 300 candidate quality checks passed. Per-request latency rejection and safe fallback remain; a P95 pass does not make every individual request eligible.

Targeted tests: 31 passed after each fix. Full application/adversarial/frontend regression ran once after the gate passed: **2017 passed, 0 failed, 0 skipped**. Final evaluator disagreements: 0 across 1371 cases and 4104 fallback comparisons. Retention: 474 passed, 0 failed. No frozen safety invariant changed.

Gemini cache remains UNKNOWN => NO_OP. Cache-accounting blocker remains OPEN. Optimization remains disabled. Mock token counts/prices are TEST DATA; this is not live provider calibration, real economics or a production-readiness claim.

Lifetime reservations unchanged: $0.30568923. No additional live traffic or ledger reset. Next priority: establish one provider/profile where cache impact is known; no P2/P3/P4 traffic was started.

[Previous complete report](siriusx-beta2-integrity-remediation/PRE_FAST_PRIVATE_BETA_REMEDIATION_REPORT.md) is preserved byte-for-byte, with all prior benchmark failures, safety findings and tables. Current metadata: `siriusx-beta2-integrity-remediation/fast-status.json`. Latency changes stopped when this representative gate passed.
