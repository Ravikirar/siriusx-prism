# SiriusX Prism Beta.2 — offline integrity/evaluation remediation

OPTIMIZATION BETA: BLOCKED BY LATENCY

No deployment or live provider calls. Frozen RC1, operational Beta.2 source, release archives, 500 ms limit, cache rules and authoritative live ledgers remain unchanged. This is a separate offline candidate; Tranche 2 is NOT APPROVED. Gemini UNKNOWN still means NO_OP.

Old evaluator P95: **862.476 ms**. New evaluator P95, including original snapshot construction: **180.125 ms**. Reduction: 682.352 ms (79.12%).

Old total dedupe P95: **1827.619 ms**. New total dedupe P95: **1966.677 ms**. Signed reduction: -139.058 ms (-7.61%). A negative reduction is a regression, not a saving. Host/process availability varied substantially; these observed totals are not normalized or represented as a controlled CPU-only causal effect.

The exact duplicate-removal loop and byte IPC are inexpensive. The candidate eliminates repeated whole-text integrity scans using exact canonical identity, while keeping original self-validity checks. Worker availability/replenishment now dominates many slow requests: the unchanged supervisor leases fresh one-shot processes from a bounded ready pool. Faster worker execution can expose pool refill waits. Module import after leasing is reported separately.

Largest remaining measured stage: **Worker startup/lease**, worst cohort/run P95 **1449.397 ms**. The three largest independent stage P95s are Worker startup/lease: 1449.397 ms; Integrity/evaluation INCLUDING original snapshot: 180.125 ms; Authentication: 179.750 ms. These are separate distributions, not additive contributions to one request.

Before-change median/P95 tables for both isolated and rejected in-process paths are preserved in [BASELINE.md](siriusx-beta2-integrity-remediation/BASELINE.md). With the additional worker-context timing included, the three largest baseline independent stage P95s across repeated cohorts were Worker startup/lease: 1004.963 ms; Integrity/evaluation INCLUDING original snapshot: 862.476 ms; Worker context construction: 228.470 ms. The repeated-pass audit is [AUDIT.md](siriusx-beta2-integrity-remediation/AUDIT.md).

## What changed, and what stays

One immutable IntegritySnapshot is derived from the original inside its supervised worker. It binds the exact original bytes, fixed fields, complete evidence units, ordering, tool protocol and protection permissions. A deterministic TransformDelta contains removed/retained integer unit IDs, order, byte counts and protected flags. No hash/fingerprint or inferred semantic match authorizes removal. Snapshots remain request-local, suppress content repr and refuse pickle; they never enter IPC, telemetry or files.

Equal canonical bytes mathematically prove equal number/date/ID/sign/unit/percentage, negation, constraint and variable counters. Protected fixed-field metadata is extracted once; complete retained evidence bytes protect all remaining values, including matches crossing boundaries. Anchor presence, code-fence validity, strict JSON/schema and provenance self-validity still run. Changed, malformed or unsupported representations use the frozen evaluator. No regex grammar or Unicode normalization is changed. Frozen execution, independent transform/prefix/protected checks, fallback, quality floors, repricing and final route/spend/revocation checks remain.

The core tool validator was already O(n) using dicts/sets/deque. The snapshot reuses its original validity only after exact unchanged tool/message evidence and identical protocol binding. The authoritative transformed native-shaped count is performed once and reused; separate frozen heuristic structure counts remain estimates and cannot replace provider framing. Repricing consumes derived values. Telemetry already occurs after dispatch, so no new queue or changed journal durability/loss semantics was introduced. The detailed pass audit and preserved before-change tables are in the evidence directory.

## Differential safety findings

One preliminary discrepancy was found in a deliberately changed tool-policy reuse case: a snapshot prepared with unordered results could wrongly pass after ordered results became required. Qualification stopped. Exact tool-protocol and chunk-permission binding was added; fresh-policy rejection now matches the old evaluator. The discrepancy and all preliminary samples are preserved. All three final repeats below were rerun on corrected code.

Final old-vs-new disagreements: **0** across 1371 deterministic corpus cases and 4104 fallback comparisons, plus stale-policy/protection, tool-chain, deep JSON, malformed input, code/variable/entity/numeric/negation/schema/provenance and supervised callback regression tests. Results match status, confidence, ordered failed checks, every integrity status and semantic summary; only observational latency and independent fallback UUIDs are excluded. External PASS/WARN/FAIL/UNKNOWN callbacks remain isolated.

## Three final repeated complete-path benchmarks

100 MEDIUM, 100 LARGE and 100 VERY_LARGE requests per run; the same frozen corpus and provider parameters. Cold/slow/fallback samples are included. Ordinary median (P50), nearest-rank P90/P95/P99; worst cohort P95 per run, never an average of bad P95s. No tracing, recursive profiling or tracemalloc in qualification. All instrumentation overhead is included.

| Run | Cohort | Median/P50 ms | P90 | P95 | P99 | Candidate PASS | Missing child timing | Mock optimized sends |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| 1 | MEDIUM | 519.935 | 1220.034 | 1281.650 | 1375.061 | 100/100 | 0 | 0 |
| 1 | LARGE | 804.224 | 1077.827 | 1120.501 | 1279.874 | 100/100 | 0 | 29 |
| 1 | VERY_LARGE | 1068.445 | 1444.057 | 1517.496 | 2004.519 | 100/100 | 0 | 0 |
| 2 | MEDIUM | 936.197 | 1653.797 | 1750.554 | 2050.155 | 100/100 | 0 | 0 |
| 2 | LARGE | 1079.855 | 1463.551 | 1742.512 | 2116.082 | 100/100 | 0 | 18 |
| 2 | VERY_LARGE | 968.177 | 1330.646 | 1485.500 | 1534.785 | 100/100 | 0 | 0 |
| 3 | MEDIUM | 1011.634 | 1535.382 | 1966.677 | 2148.987 | 99/100 | 1 | 0 |
| 3 | LARGE | 869.711 | 1196.840 | 1220.685 | 1424.116 | 100/100 | 0 | 3 |
| 3 | VERY_LARGE | 855.489 | 1097.334 | 1198.520 | 1345.632 | 100/100 | 0 | 0 |

Run 1 worst P95: 1517.496 ms. Run 2: 1750.554 ms. Run 3: 1966.677 ms. 500 ms latency gate: **FAIL**.

Missing child measurements follow a failed/unfinished worker outcome. They are unavailable, never invented as zero. Every full-path timing stays included, including safe raw fallback. Missing child timing alone does not establish the precise worker fault cause. Candidate quality PASS does not override latency, negative economics, current privacy or cache gates.

Every counted mock optimized send met the unchanged 500 ms final pre-dispatch limit individually. These are socket-free synthetic tests with disposable mock controls, not live optimization enablement. The whole-workload P95 gate still fails.

Conservative P95 with separately measured durable post-provider telemetry added: 1968.051 ms. No provider/network waiting is removed from these mocked paths. All counts/prices are TEST DATA, not live Gemini usage, account calibration, invoices or marketing savings.

## Preserved preliminary runs — not qualification

These 900 complete-path samples preceded the policy-binding correction. They remain in the evidence and distributions, including slow paths and missing worker measurements. They do not qualify the corrected implementation. Missing child measurements are not substituted with zero; full-path timings include the resulting fallback.

| Run | Cohort | Median/P50 ms | P90 | P95 | P99 | Candidate PASS | Missing child timing |
|---|---|---:|---:|---:|---:|---:|---:|
| 1 | MEDIUM | 422.915 | 617.321 | 658.721 | 738.578 | 100/100 | 0 |
| 1 | LARGE | 417.992 | 585.992 | 642.077 | 812.315 | 100/100 | 0 |
| 1 | VERY_LARGE | 477.667 | 623.668 | 671.788 | 743.413 | 100/100 | 0 |
| 2 | MEDIUM | 434.592 | 729.974 | 749.618 | 971.174 | 100/100 | 0 |
| 2 | LARGE | 703.497 | 964.955 | 1180.582 | 1323.751 | 100/100 | 0 |
| 2 | VERY_LARGE | 1247.750 | 2240.973 | 2388.499 | 2537.163 | 90/100 | 10 |
| 3 | MEDIUM | 687.808 | 1708.493 | 1829.515 | 2095.650 | 100/100 | 0 |
| 3 | LARGE | 1093.880 | 1639.608 | 1760.933 | 2233.246 | 99/100 | 1 |
| 3 | VERY_LARGE | 1307.849 | 1942.347 | 2087.585 | 2716.054 | 98/100 | 2 |

## Stage distributions — old and new, 300 samples per cohort

Inclusive stages overlap; component quantiles must not be added. Snapshot preparation is included in integrity/evaluation, even though it occurs before execution. Recount and repricing sum worker and parent safeguards.

### OLD_ISOLATED / MEDIUM

| Stage | Measured/300 | Median ms | P90 | P95 | P99 |
|---|---:|---:|---:|---:|---:|
| Duplicate transform | 299 | 3.243 | 6.884 | 8.692 | 9.722 |
| Worker startup/lease | 300 | 189.014 | 890.125 | 945.308 | 1044.073 |
| Worker module import | 299 | 0.296 | 1.141 | 1.392 | 2.174 |
| Serialization + IPC | 299 | 1.089 | 2.170 | 2.562 | 5.110 |
| Process/IPC overhead (inclusive) | 299 | 202.634 | 906.787 | 963.684 | 1078.402 |
| Integrity/evaluation INCLUDING original snapshot | 299 | 93.178 | 220.218 | 230.116 | 243.861 |
| Worker context construction | 299 | 27.302 | 61.307 | 65.110 | 71.391 |
| Worker execution (inclusive) | 299 | 144.554 | 338.787 | 349.784 | 381.986 |
| Token recount | 299 | 18.187 | 28.381 | 31.222 | 59.942 |
| Post-transform repricing | 299 | 14.591 | 22.067 | 25.072 | 27.665 |
| Authentication | 300 | 117.238 | 160.678 | 169.447 | 175.897 |
| Final policy/pre-dispatch checks | 300 | 13.358 | 16.827 | 17.977 | 21.077 |
| Durable post-provider telemetry | 300 | 2.992 | 4.221 | 4.445 | 4.966 |
| TOTAL pre-provider path | 300 | 625.414 | 1541.683 | 1600.563 | 1689.466 |
| TOTAL plus durable telemetry | 300 | 628.123 | 1546.300 | 1604.090 | 1693.892 |

### OLD_ISOLATED / LARGE

| Stage | Measured/300 | Median ms | P90 | P95 | P99 |
|---|---:|---:|---:|---:|---:|
| Duplicate transform | 298 | 12.748 | 19.214 | 20.817 | 23.990 |
| Worker startup/lease | 300 | 0.224 | 102.194 | 120.414 | 225.544 |
| Worker module import | 298 | 0.527 | 1.082 | 1.191 | 1.834 |
| Serialization + IPC | 298 | 2.476 | 4.310 | 4.689 | 5.038 |
| Process/IPC overhead (inclusive) | 298 | 25.188 | 118.526 | 135.174 | 235.978 |
| Integrity/evaluation INCLUDING original snapshot | 298 | 518.510 | 584.768 | 609.136 | 661.534 |
| Worker context construction | 298 | 110.518 | 135.938 | 143.404 | 152.464 |
| Worker execution (inclusive) | 298 | 749.089 | 837.735 | 866.388 | 934.580 |
| Token recount | 298 | 28.367 | 36.135 | 59.910 | 74.172 |
| Post-transform repricing | 298 | 17.839 | 24.942 | 25.953 | 28.157 |
| Authentication | 300 | 150.137 | 172.159 | 179.980 | 186.653 |
| Final policy/pre-dispatch checks | 300 | 15.389 | 18.456 | 19.500 | 21.107 |
| Durable post-provider telemetry | 300 | 3.484 | 4.577 | 4.807 | 5.117 |
| TOTAL pre-provider path | 300 | 1169.302 | 1308.337 | 1350.795 | 1572.047 |
| TOTAL plus durable telemetry | 300 | 1173.439 | 1312.251 | 1354.225 | 1576.854 |

### OLD_ISOLATED / VERY_LARGE

| Stage | Measured/300 | Median ms | P90 | P95 | P99 |
|---|---:|---:|---:|---:|---:|
| Duplicate transform | 296 | 19.427 | 28.274 | 30.845 | 33.478 |
| Worker startup/lease | 300 | 0.047 | 0.057 | 0.080 | 1168.286 |
| Worker module import | 298 | 0.566 | 1.237 | 1.629 | 2.128 |
| Serialization + IPC | 296 | 3.297 | 5.038 | 5.883 | 6.477 |
| Process/IPC overhead (inclusive) | 296 | 22.191 | 27.246 | 28.638 | 82.649 |
| Integrity/evaluation INCLUDING original snapshot | 296 | 723.133 | 810.617 | 837.694 | 909.923 |
| Worker context construction | 296 | 182.783 | 210.208 | 223.689 | 236.410 |
| Worker execution (inclusive) | 296 | 1076.833 | 1183.958 | 1214.507 | 1327.114 |
| Token recount | 296 | 33.466 | 41.804 | 43.385 | 55.124 |
| Post-transform repricing | 296 | 17.078 | 22.935 | 24.333 | 26.814 |
| Authentication | 300 | 145.990 | 167.579 | 172.222 | 187.825 |
| Final policy/pre-dispatch checks | 300 | 15.025 | 18.419 | 19.317 | 20.774 |
| Durable post-provider telemetry | 300 | 3.484 | 4.489 | 4.747 | 5.219 |
| TOTAL pre-provider path | 300 | 1502.594 | 1645.536 | 1723.211 | 2294.081 |
| TOTAL plus durable telemetry | 300 | 1506.262 | 1648.949 | 1727.743 | 2297.779 |

### NEW_ISOLATED_GUARDED / MEDIUM

| Stage | Measured/300 | Median ms | P90 | P95 | P99 |
|---|---:|---:|---:|---:|---:|
| Duplicate transform | 299 | 3.022 | 5.290 | 5.772 | 7.623 |
| Worker startup/lease | 300 | 412.029 | 1168.179 | 1356.539 | 1597.824 |
| Worker module import | 300 | 16.529 | 23.238 | 25.833 | 29.239 |
| Serialization + IPC | 299 | 1.136 | 1.846 | 2.115 | 3.135 |
| Process/IPC overhead (inclusive) | 299 | 357.342 | 1204.080 | 1390.411 | 1642.354 |
| Integrity/evaluation INCLUDING original snapshot | 299 | 30.088 | 43.159 | 49.003 | 67.899 |
| Worker context construction | 299 | 28.367 | 40.019 | 46.967 | 73.749 |
| Worker execution (inclusive) | 299 | 90.624 | 123.758 | 147.175 | 217.412 |
| Token recount | 299 | 14.533 | 19.357 | 21.596 | 28.918 |
| Post-transform repricing | 299 | 11.643 | 18.691 | 19.971 | 28.043 |
| Authentication | 300 | 105.656 | 142.902 | 153.566 | 194.066 |
| Final policy/pre-dispatch checks | 300 | 11.493 | 14.795 | 15.922 | 26.926 |
| Durable post-provider telemetry | 300 | 2.421 | 3.415 | 3.916 | 4.893 |
| TOTAL pre-provider path | 300 | 679.223 | 1531.469 | 1736.415 | 2103.817 |
| TOTAL plus durable telemetry | 300 | 682.299 | 1533.648 | 1738.566 | 2107.732 |

### NEW_ISOLATED_GUARDED / LARGE

| Stage | Measured/300 | Median ms | P90 | P95 | P99 |
|---|---:|---:|---:|---:|---:|
| Duplicate transform | 300 | 7.962 | 11.920 | 13.311 | 15.264 |
| Worker startup/lease | 300 | 379.754 | 851.067 | 906.692 | 1469.113 |
| Worker module import | 300 | 17.189 | 22.334 | 24.613 | 27.514 |
| Serialization + IPC | 300 | 2.019 | 3.156 | 3.415 | 4.284 |
| Process/IPC overhead (inclusive) | 300 | 414.662 | 884.626 | 940.679 | 1516.349 |
| Integrity/evaluation INCLUDING original snapshot | 300 | 71.038 | 89.615 | 99.932 | 114.488 |
| Worker context construction | 300 | 62.250 | 78.900 | 85.899 | 97.286 |
| Worker execution (inclusive) | 300 | 199.201 | 243.926 | 274.601 | 315.366 |
| Token recount | 300 | 19.071 | 23.652 | 25.753 | 28.923 |
| Post-transform repricing | 300 | 12.037 | 16.910 | 18.525 | 21.845 |
| Authentication | 300 | 107.605 | 134.782 | 140.695 | 158.738 |
| Final policy/pre-dispatch checks | 300 | 11.933 | 14.361 | 15.173 | 17.314 |
| Durable post-provider telemetry | 300 | 2.534 | 3.306 | 3.536 | 4.554 |
| TOTAL pre-provider path | 300 | 933.055 | 1312.950 | 1433.450 | 1963.249 |
| TOTAL plus durable telemetry | 300 | 936.888 | 1315.164 | 1436.173 | 1966.335 |

### NEW_ISOLATED_GUARDED / VERY_LARGE

| Stage | Measured/300 | Median ms | P90 | P95 | P99 |
|---|---:|---:|---:|---:|---:|
| Duplicate transform | 300 | 13.511 | 19.335 | 21.628 | 26.796 |
| Worker startup/lease | 300 | 223.971 | 592.566 | 643.557 | 1363.287 |
| Worker module import | 300 | 18.172 | 23.873 | 26.280 | 29.927 |
| Serialization + IPC | 300 | 3.169 | 4.826 | 5.303 | 6.010 |
| Process/IPC overhead (inclusive) | 300 | 257.755 | 624.299 | 686.436 | 1412.569 |
| Integrity/evaluation INCLUDING original snapshot | 300 | 115.734 | 157.581 | 172.451 | 197.330 |
| Worker context construction | 300 | 114.979 | 151.460 | 170.341 | 205.635 |
| Worker execution (inclusive) | 300 | 329.645 | 448.447 | 482.876 | 532.834 |
| Token recount | 300 | 25.631 | 32.724 | 35.662 | 44.586 |
| Post-transform repricing | 300 | 13.733 | 19.698 | 21.440 | 25.387 |
| Authentication | 300 | 121.454 | 147.785 | 153.918 | 215.941 |
| Final policy/pre-dispatch checks | 300 | 13.170 | 15.887 | 17.062 | 19.094 |
| Durable post-provider telemetry | 300 | 2.950 | 3.666 | 4.025 | 5.005 |
| TOTAL pre-provider path | 300 | 916.441 | 1330.646 | 1477.882 | 2004.519 |
| TOTAL plus durable telemetry | 300 | 919.788 | 1334.711 | 1480.611 | 2006.646 |

## Stress, regression and retention

All five maximum-size layouts passed (interleaved, tail, reversed, highly repetitive and Unicode), each at 65,000 MOCK tokens. Peak traced Python allocation: 4,830,004 bytes. The 32 MiB diagnostic threshold is not an OS RSS guarantee; the unchanged supervised process memory/termination boundary remains. 500 malformed jobs were refused. Tracemalloc runs are separate from latency qualification. Cancellation, worker hang/crash, callback isolation, privacy, evaluator, economics, tools, dedupe and frontend tests were rerun.

Tests passed: **2015** (1989 Python + 26 frontend). Tests failed: **0**. Skipped: 0. Distinct tests are counted once; targeted reruns, corpus examples and benchmark requests are not added as tests.

Regression scope: frozen RC1 core/adversarial suites, Beta.1 additions, Beta.2 suites, prior latency-investigation regressions, the new candidate tests and the core/beta frontend suites. Identical retained copies of the core suite are counted once.

Retention: 474 passed, 0 failed. Frozen RC1 and prior Beta source/archive pins, Gemini classifier, controls, revocation and authoritative ledger are unchanged. The prior root report is archived byte-identically before this explicitly requested update. Lifetime reservations remain $0.30568923; live calls added: 0. No deployment or Tranche 2 approval.

Metadata privacy: 53 JSON files inspected recursively, zero forbidden fields or synthetic content canaries. Read-only host verification confirms zero beta listeners on port 8191 and zero live beta runners. These observations do not replace the preserved control/revocation and ledger checks.

500 ms latency gate: FAIL  
Cache eligibility gate: BLOCKED — STILL UNKNOWN for Gemini  
Safety semantics changed: NO  
External isolation changed: NO  
Experimental in-process path adopted: NO  
RC1 changed: NO  
Tests passed: 2015  
Tests failed: 0

OPTIMIZATION BETA: BLOCKED BY LATENCY

Generated UTC: 2026-09-27T17:31:29.041432+00:00
