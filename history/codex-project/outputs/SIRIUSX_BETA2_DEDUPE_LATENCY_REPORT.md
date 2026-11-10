# SiriusX Prism Beta.2 — offline dedupe latency investigation

**OPTIMIZATION BETA: BLOCKED BY LATENCY.** Cache accounting remains OPEN. Process isolation is retained; the shared-process candidate is not approved or installed. No application source, frozen RC1, Gemini classifier, 500 ms policy, retained live state or release archive changed. No live calls or deployment.

Final qualification: 1,800 mock requests, 100 per cohort and path in each of three repeats. Worst complete-path P95: old isolated 1831.570 ms; in-process candidate 1408.537 ms. Both include authentication, privacy/spend checks, native-shaped counting, every execution/integrity check, post-transform repricing and generation-dispatch preflight. The separately timed durable telemetry write is added conservatively although production performs it after the provider.

The duplicate-removal loop is a small component. Repeated structure analysis/canonicalization and deterministic integrity evaluation dominate CPU work; one-shot worker availability/startup can dominate individual isolated requests. Actual JSON envelope serialization and byte transfer are small. Removing the process does not remove the integrity checks or the parent work. Authentication is baseline work, not all attributable to dedupe. Component quantiles are not additive.

Measured call sites: [exact duplicate transform](C:/Users/Admin/Documents/Codex/2026-09-26/https-chatgpt-com-share-6ab730e7-0e6c/outputs/siriusx/siriusx_optimizer/strategies/deduplicate.py:10), [worker lease/startup](C:/Users/Admin/Documents/Codex/2026-09-26/https-chatgpt-com-share-6ab730e7-0e6c/outputs/siriusx/siriusx_optimizer/plugins/supervisor.py:213), [execution validation and recount](C:/Users/Admin/Documents/Codex/2026-09-26/https-chatgpt-com-share-6ab730e7-0e6c/outputs/siriusx/siriusx_optimizer/strategies/base.py:366), [Beta.2 integrity orchestration](C:/Users/Admin/Documents/Codex/2026-09-26/https-chatgpt-com-share-6ab730e7-0e6c/outputs/siriusx-beta2/siriusx_beta2/fixtures.py:148), [negation check](C:/Users/Admin/Documents/Codex/2026-09-26/https-chatgpt-com-share-6ab730e7-0e6c/outputs/siriusx/siriusx_optimizer/evaluation.py:224), [constraint check](C:/Users/Admin/Documents/Codex/2026-09-26/https-chatgpt-com-share-6ab730e7-0e6c/outputs/siriusx/siriusx_optimizer/evaluation.py:225), [numeric check](C:/Users/Admin/Documents/Codex/2026-09-26/https-chatgpt-com-share-6ab730e7-0e6c/outputs/siriusx/siriusx_optimizer/evaluation.py:226). The separate VERY_LARGE check diagnosis measured P95 229.905 ms for numeric scans, 191.747 ms for constraint scans and 123.278 ms for negation scans. These are diagnostic distributions, not replacements for the full-path measurements.

Transform-only P95: 32.909 ms  
Process/IPC overhead P95: 1024.109 ms  
Integrity/evaluation P95: 862.476 ms  
Repricing P95: 27.749 ms  
Total old path P95: 1831.570 ms  
Total new path P95: 1408.537 ms

These headline components are the worst isolated-cohort P95 across the three repeats; the new total is the corresponding worst candidate-cohort P95. Full per-cohort/path distributions follow.

## Ownership and execution boundary

Trusted internal classification: **YES**, for the exact registered SiriusX DEDUPLICATE code and the closed fixture-only kernel. It removes only complete exact duplicate units with trusted permission. The prototype accepts fixed cohort/layout IDs and a validated non-secret nonce; it cannot accept raw requests, callbacks, module paths, user code, custom counters/evaluators or URLs. No network client exists inside the kernel. The small linear-context change replaces quadratic permission enumeration with equivalent fixture permissions; planning metadata equivalence is tested.

This classification does not approve the entire in-process execution path. Input and operation counts are finite, but synchronous C/Python integrity stages cannot be interrupted midway by a thread deadline. Cancellation drains work before releasing its single admission, so it cannot guarantee a 500 ms completion bound. The event loop can also wait for the GIL. A measured Python allocation limit is not an OS-enforced memory limit for the entire process. Thus the broader approved in-process path is **NO**. Custom/external callbacks remain supervised or rejected by the unchanged registry. No registered frozen method or security rule was replaced in application source.

## Three final complete-path repeats

| Run | Cohort | Path | Median ms | P90 | P95 | P99 | Candidate quality PASS / 100 | Dedupe selected |
|---|---|---|---:|---:|---:|---:|---:|---:|
| 1 | MEDIUM | isolated | 582.485 | 804.062 | 843.608 | 967.822 | 100 | 0 |
| 1 | MEDIUM | trusted | 603.930 | 644.029 | 653.677 | 705.748 | 100 | 0 |
| 1 | LARGE | isolated | 629.394 | 691.430 | 714.766 | 739.638 | 100 | 0 |
| 1 | LARGE | trusted | 941.385 | 1011.377 | 1039.188 | 1094.386 | 18 | 6 |
| 1 | VERY_LARGE | isolated | 883.029 | 962.803 | 992.536 | 1126.388 | 100 | 0 |
| 1 | VERY_LARGE | trusted | 1148.044 | 1290.118 | 1312.545 | 1361.045 | 0 | 0 |
| 2 | MEDIUM | isolated | 561.086 | 656.943 | 696.037 | 743.464 | 100 | 0 |
| 2 | MEDIUM | trusted | 543.623 | 584.486 | 588.052 | 599.845 | 100 | 0 |
| 2 | LARGE | isolated | 1226.812 | 1358.383 | 1416.876 | 1576.854 | 99 | 0 |
| 2 | LARGE | trusted | 873.744 | 947.491 | 981.894 | 1040.893 | 3 | 0 |
| 2 | VERY_LARGE | isolated | 1578.794 | 1737.072 | 1831.570 | 2351.195 | 97 | 0 |
| 2 | VERY_LARGE | trusted | 1231.603 | 1350.630 | 1408.537 | 1533.857 | 0 | 0 |
| 3 | MEDIUM | isolated | 1179.489 | 1620.175 | 1675.102 | 1855.286 | 99 | 0 |
| 3 | MEDIUM | trusted | 563.399 | 603.821 | 620.327 | 641.498 | 100 | 0 |
| 3 | LARGE | isolated | 1204.327 | 1297.821 | 1323.543 | 1462.704 | 99 | 0 |
| 3 | LARGE | trusted | 881.181 | 935.621 | 949.198 | 989.333 | 2 | 0 |
| 3 | VERY_LARGE | isolated | 1529.015 | 1620.235 | 1642.674 | 1850.206 | 99 | 0 |
| 3 | VERY_LARGE | trusted | 1166.590 | 1228.383 | 1242.569 | 1279.714 | 0 | 0 |

A deadline-discarded candidate is UNKNOWN and cannot be forwarded. Its entire draining and fallback time remains in the total-path distribution. Its mock output can still pass because the original request is used. Medium requests can also be NO_OP because the two count reservations and other costs exceed the avoided input cost. No token-only selection or cache inference is used.

## Stage distributions — 300 per cohort and path

Median uses the ordinary median; P90/P95/P99 use nearest rank. Stages marked inclusive contain other listed components. Token recount sums the post-transform frozen structure count and the parent native-shaped count. Repricing sums frozen execution repricing and final parent quote/planner evaluation. Serialization/IPC is measured encode/send plus receive residual after worker function execution; module-load wait and process cleanup belong to all-process overhead. Missing child measurements after a worker failure are excluded from that component, never invented as zero. All total-path samples are retained.

### MEDIUM — isolated

| Component | Measured / 300 | Median ms | P90 | P95 | P99 |
|---|---:|---:|---:|---:|---:|
| Duplicate detection / transform only | 299 | 3.243 | 6.884 | 8.692 | 9.722 |
| Worker lease/startup | 300 | 189.014 | 890.125 | 945.308 | 1044.073 |
| Serialization + IPC | 299 | 1.089 | 2.170 | 2.562 | 5.110 |
| Worker execution (inclusive) | 299 | 144.554 | 338.787 | 349.784 | 381.986 |
| Result deserialization | 299 | 0.901 | 1.772 | 2.035 | 2.192 |
| Integrity / evaluation | 299 | 93.178 | 220.218 | 230.116 | 243.861 |
| Token recount | 299 | 18.187 | 28.381 | 31.222 | 59.942 |
| Post-transform repricing | 299 | 14.591 | 22.067 | 25.072 | 27.665 |
| Telemetry | 300 | 2.992 | 4.221 | 4.445 | 4.966 |
| Total pre-provider optimization path | 300 | 625.414 | 1541.683 | 1600.563 | 1689.466 |
| Complete path plus telemetry (gate) | 300 | 628.123 | 1546.300 | 1604.090 | 1693.892 |
| All process / IPC overhead | 299 | 202.634 | 906.787 | 963.684 | 1078.402 |
| Worker context construction | 299 | 27.302 | 61.307 | 65.110 | 71.391 |
| Worker deterministic quality checks | 299 | 76.055 | 184.741 | 191.948 | 199.545 |
| Worker canonical duplicate detection | 299 | 12.553 | 29.031 | 32.509 | 37.043 |
| Worker strategy execution (inclusive) | 299 | 22.076 | 47.540 | 51.847 | 59.317 |
| Parent analysis and planning setup | 300 | 10.341 | 15.913 | 17.533 | 18.863 |
| Authentication | 300 | 117.238 | 160.678 | 169.447 | 175.897 |
| Generation dispatch preflight | 300 | 11.654 | 14.534 | 15.497 | 18.465 |

### MEDIUM — trusted

| Component | Measured / 300 | Median ms | P90 | P95 | P99 |
|---|---:|---:|---:|---:|---:|
| Duplicate detection / transform only | 300 | 4.949 | 6.007 | 6.808 | 8.675 |
| Worker lease/startup | 300 | 0.000 | 0.000 | 0.000 | 0.000 |
| Serialization + IPC | 300 | 0.000 | 0.000 | 0.000 | 0.000 |
| Worker execution (inclusive) | 300 | 252.008 | 271.377 | 282.493 | 319.762 |
| Result deserialization | 300 | 0.000 | 0.000 | 0.000 | 0.000 |
| Integrity / evaluation | 300 | 173.862 | 187.047 | 191.345 | 219.688 |
| Token recount | 300 | 58.706 | 63.272 | 64.451 | 67.839 |
| Post-transform repricing | 300 | 15.615 | 19.269 | 20.687 | 26.047 |
| Telemetry | 300 | 3.419 | 4.067 | 4.415 | 5.404 |
| Total pre-provider optimization path | 300 | 567.361 | 616.562 | 631.462 | 665.626 |
| Complete path plus telemetry (gate) | 300 | 571.643 | 620.327 | 635.585 | 669.277 |
| All process / IPC overhead | 300 | 0.000 | 0.000 | 0.000 | 0.000 |
| Worker context construction | 300 | 33.710 | 37.803 | 41.046 | 48.217 |
| Worker deterministic quality checks | 300 | 144.711 | 155.198 | 160.594 | 178.537 |
| Worker canonical duplicate detection | 300 | 21.833 | 24.818 | 26.573 | 29.667 |
| Worker strategy execution (inclusive) | 300 | 33.756 | 39.318 | 42.630 | 55.354 |
| Parent analysis and planning setup | 300 | 10.967 | 13.855 | 15.017 | 16.537 |
| Authentication | 300 | 144.606 | 155.960 | 159.661 | 164.250 |
| Generation dispatch preflight | 300 | 13.898 | 16.357 | 17.023 | 19.123 |

### LARGE — isolated

| Component | Measured / 300 | Median ms | P90 | P95 | P99 |
|---|---:|---:|---:|---:|---:|
| Duplicate detection / transform only | 298 | 12.748 | 19.214 | 20.817 | 23.990 |
| Worker lease/startup | 300 | 0.224 | 102.194 | 120.414 | 225.544 |
| Serialization + IPC | 298 | 2.476 | 4.310 | 4.689 | 5.038 |
| Worker execution (inclusive) | 298 | 749.089 | 837.735 | 866.388 | 934.580 |
| Result deserialization | 298 | 2.063 | 3.734 | 4.240 | 4.636 |
| Integrity / evaluation | 298 | 518.510 | 584.768 | 609.136 | 661.534 |
| Token recount | 298 | 28.367 | 36.135 | 59.910 | 74.172 |
| Post-transform repricing | 298 | 17.839 | 24.942 | 25.953 | 28.157 |
| Telemetry | 300 | 3.484 | 4.577 | 4.807 | 5.117 |
| Total pre-provider optimization path | 300 | 1169.302 | 1308.337 | 1350.795 | 1572.047 |
| Complete path plus telemetry (gate) | 300 | 1173.439 | 1312.251 | 1354.225 | 1576.854 |
| All process / IPC overhead | 298 | 25.188 | 118.526 | 135.174 | 235.978 |
| Worker context construction | 298 | 110.518 | 135.938 | 143.404 | 152.464 |
| Worker deterministic quality checks | 298 | 399.471 | 460.307 | 474.001 | 518.558 |
| Worker canonical duplicate detection | 298 | 93.729 | 114.840 | 117.335 | 131.654 |
| Worker strategy execution (inclusive) | 298 | 86.104 | 109.742 | 114.825 | 126.508 |
| Parent analysis and planning setup | 300 | 19.520 | 26.716 | 28.259 | 31.369 |
| Authentication | 300 | 150.137 | 172.159 | 179.980 | 186.653 |
| Generation dispatch preflight | 300 | 13.323 | 16.182 | 17.209 | 18.431 |

### LARGE — trusted

| Component | Measured / 300 | Median ms | P90 | P95 | P99 |
|---|---:|---:|---:|---:|---:|
| Duplicate detection / transform only | 300 | 12.416 | 14.431 | 16.095 | 19.465 |
| Worker lease/startup | 300 | 0.000 | 0.000 | 0.000 | 0.000 |
| Serialization + IPC | 300 | 0.000 | 0.000 | 0.000 | 0.000 |
| Worker execution (inclusive) | 300 | 567.125 | 622.120 | 662.346 | 719.745 |
| Result deserialization | 300 | 0.000 | 0.000 | 0.000 | 0.000 |
| Integrity / evaluation | 300 | 422.903 | 460.931 | 488.715 | 537.099 |
| Token recount | 300 | 65.381 | 71.586 | 73.422 | 77.230 |
| Post-transform repricing | 300 | 3.227 | 4.807 | 10.319 | 15.540 |
| Telemetry | 300 | 3.383 | 4.254 | 4.588 | 5.235 |
| Total pre-provider optimization path | 300 | 887.679 | 971.874 | 1004.459 | 1037.047 |
| Complete path plus telemetry (gate) | 300 | 890.827 | 975.488 | 1006.528 | 1041.581 |
| All process / IPC overhead | 300 | 0.000 | 0.000 | 0.000 | 0.000 |
| Worker context construction | 300 | 52.797 | 61.270 | 68.364 | 78.883 |
| Worker deterministic quality checks | 300 | 354.401 | 386.215 | 398.169 | 446.558 |
| Worker canonical duplicate detection | 300 | 52.215 | 62.171 | 67.446 | 123.819 |
| Worker strategy execution (inclusive) | 300 | 72.044 | 84.147 | 88.994 | 103.490 |
| Parent analysis and planning setup | 300 | 17.948 | 22.561 | 24.815 | 31.100 |
| Authentication | 300 | 143.563 | 159.481 | 164.497 | 181.667 |
| Generation dispatch preflight | 300 | 13.650 | 16.494 | 17.386 | 19.721 |

### VERY_LARGE — isolated

| Component | Measured / 300 | Median ms | P90 | P95 | P99 |
|---|---:|---:|---:|---:|---:|
| Duplicate detection / transform only | 296 | 19.427 | 28.274 | 30.845 | 33.478 |
| Worker lease/startup | 300 | 0.047 | 0.057 | 0.080 | 1168.286 |
| Serialization + IPC | 296 | 3.297 | 5.038 | 5.883 | 6.477 |
| Worker execution (inclusive) | 296 | 1076.833 | 1183.958 | 1214.507 | 1327.114 |
| Result deserialization | 296 | 3.063 | 5.348 | 5.805 | 6.220 |
| Integrity / evaluation | 296 | 723.133 | 810.617 | 837.694 | 909.923 |
| Token recount | 296 | 33.466 | 41.804 | 43.385 | 55.124 |
| Post-transform repricing | 296 | 17.078 | 22.935 | 24.333 | 26.814 |
| Telemetry | 300 | 3.484 | 4.489 | 4.747 | 5.219 |
| Total pre-provider optimization path | 300 | 1502.594 | 1645.536 | 1723.211 | 2294.081 |
| Complete path plus telemetry (gate) | 300 | 1506.262 | 1648.949 | 1727.743 | 2297.779 |
| All process / IPC overhead | 296 | 22.191 | 27.246 | 28.638 | 82.649 |
| Worker context construction | 296 | 182.783 | 210.208 | 223.689 | 236.410 |
| Worker deterministic quality checks | 296 | 602.723 | 675.758 | 702.412 | 763.248 |
| Worker canonical duplicate detection | 296 | 88.650 | 107.249 | 111.098 | 122.548 |
| Worker strategy execution (inclusive) | 296 | 125.181 | 150.349 | 155.645 | 172.462 |
| Parent analysis and planning setup | 300 | 25.297 | 34.174 | 36.833 | 42.094 |
| Authentication | 300 | 145.990 | 167.579 | 172.222 | 187.825 |
| Generation dispatch preflight | 300 | 13.175 | 16.072 | 17.005 | 18.384 |

### VERY_LARGE — trusted

| Component | Measured / 300 | Median ms | P90 | P95 | P99 |
|---|---:|---:|---:|---:|---:|
| Duplicate detection / transform only | 300 | 18.597 | 22.818 | 27.155 | 31.055 |
| Worker lease/startup | 300 | 0.000 | 0.000 | 0.000 | 0.000 |
| Serialization + IPC | 300 | 0.000 | 0.000 | 0.000 | 0.000 |
| Worker execution (inclusive) | 300 | 826.431 | 957.770 | 983.824 | 1072.812 |
| Result deserialization | 300 | 0.000 | 0.000 | 0.000 | 0.000 |
| Integrity / evaluation | 300 | 629.778 | 719.248 | 750.445 | 790.024 |
| Token recount | 300 | 69.827 | 76.706 | 79.331 | 84.265 |
| Post-transform repricing | 300 | 3.138 | 4.230 | 4.586 | 5.169 |
| Telemetry | 300 | 3.455 | 4.265 | 4.531 | 5.648 |
| Total pre-provider optimization path | 300 | 1173.709 | 1303.930 | 1340.421 | 1416.031 |
| Complete path plus telemetry (gate) | 300 | 1177.744 | 1307.219 | 1343.890 | 1420.423 |
| All process / IPC overhead | 300 | 0.000 | 0.000 | 0.000 | 0.000 |
| Worker context construction | 300 | 68.941 | 83.488 | 90.044 | 100.273 |
| Worker deterministic quality checks | 300 | 529.715 | 606.083 | 626.210 | 668.398 |
| Worker canonical duplicate detection | 300 | 77.943 | 91.648 | 97.038 | 109.277 |
| Worker strategy execution (inclusive) | 300 | 103.561 | 124.416 | 133.907 | 179.377 |
| Parent analysis and planning setup | 300 | 23.293 | 28.065 | 32.154 | 37.828 |
| Authentication | 300 | 143.702 | 159.701 | 168.112 | 179.152 |
| Generation dispatch preflight | 300 | 13.196 | 16.309 | 17.511 | 20.081 |

## Deterministic quality-check diagnosis

A separate in-memory statement-boundary probe uses about ten clock pairs per evaluation. It does not replace production evaluation and is not included as a qualification run. FULL_STAGE includes preparation; CONDITION_ONLY measures only the decision expression. Those nested measurements are not additive.

| Cohort | Check | Median ms | P90 | P95 | P99 |
|---|---|---:|---:|---:|---:|
| MEDIUM | CODE_CONDITION_ONLY | 1.192 | 2.433 | 2.865 | 2.899 |
| MEDIUM | CODE_FULL_STAGE | 2.631 | 4.231 | 5.293 | 5.327 |
| MEDIUM | CONSTRAINT | 21.028 | 28.638 | 34.287 | 48.254 |
| MEDIUM | NEGATION | 11.878 | 15.627 | 19.907 | 22.233 |
| MEDIUM | NUMERICAL | 25.113 | 33.267 | 36.700 | 37.067 |
| MEDIUM | PROTECTED_ANCHOR | 0.004 | 0.009 | 0.012 | 0.014 |
| MEDIUM | PROVENANCE | 0.007 | 0.011 | 0.012 | 0.012 |
| MEDIUM | STRUCTURE_CONDITION_ONLY | 0.002 | 0.004 | 0.005 | 0.005 |
| MEDIUM | STRUCTURE_FULL_STAGE | 1.290 | 2.193 | 2.967 | 3.743 |
| MEDIUM | TEMPLATE_VARIABLE | 0.811 | 1.707 | 1.823 | 2.024 |
| LARGE | CODE_CONDITION_ONLY | 7.538 | 8.356 | 8.915 | 9.460 |
| LARGE | CODE_FULL_STAGE | 15.085 | 16.210 | 16.819 | 17.431 |
| LARGE | CONSTRAINT | 104.004 | 113.374 | 113.573 | 139.693 |
| LARGE | NEGATION | 61.610 | 68.377 | 73.336 | 106.587 |
| LARGE | NUMERICAL | 128.102 | 137.605 | 144.151 | 159.367 |
| LARGE | PROTECTED_ANCHOR | 0.012 | 0.016 | 0.021 | 0.034 |
| LARGE | PROVENANCE | 0.013 | 0.017 | 0.017 | 0.019 |
| LARGE | STRUCTURE_CONDITION_ONLY | 0.005 | 0.007 | 0.008 | 0.034 |
| LARGE | STRUCTURE_FULL_STAGE | 6.292 | 7.313 | 7.547 | 7.623 |
| LARGE | TEMPLATE_VARIABLE | 4.879 | 5.486 | 5.743 | 6.339 |
| VERY_LARGE | CODE_CONDITION_ONLY | 11.435 | 13.248 | 14.676 | 16.740 |
| VERY_LARGE | CODE_FULL_STAGE | 22.727 | 25.915 | 30.406 | 32.466 |
| VERY_LARGE | CONSTRAINT | 156.239 | 178.647 | 191.747 | 209.451 |
| VERY_LARGE | NEGATION | 92.412 | 105.155 | 123.278 | 134.034 |
| VERY_LARGE | NUMERICAL | 196.206 | 223.193 | 229.905 | 248.168 |
| VERY_LARGE | PROTECTED_ANCHOR | 0.012 | 0.017 | 0.018 | 0.019 |
| VERY_LARGE | PROVENANCE | 0.016 | 0.019 | 0.024 | 0.050 |
| VERY_LARGE | STRUCTURE_CONDITION_ONLY | 0.006 | 0.008 | 0.009 | 0.009 |
| VERY_LARGE | STRUCTURE_FULL_STAGE | 9.328 | 10.507 | 10.985 | 12.843 |
| VERY_LARGE | TEMPLATE_VARIABLE | 7.273 | 8.343 | 10.077 | 12.215 |

## Stress and privacy results

Five maximum-size layouts pass independent content/integrity checks: interleaved, tail duplicates, reversed, extremely repetitive and Unicode. Each reaches exactly 65,000 MOCK tokens within the unchanged supported cap. Maximum traced Python allocation: 3,738,609 bytes (below the 32 MiB diagnostic threshold; not a hard RSS limit). Tracemalloc and its isolated semantic checks are explicitly not latency qualifiers. Instrumented execution deadline refusals are retained. Where a deadline refused execution, a separate expected duplicate projection was checked for semantic integrity only; it was never forwarded or counted as successful timed execution.

Event-loop heartbeat interval: 5 ms; worst observed gap: 70.009 ms. Worst cancellation drain after delivery: 55.080 ms. Cancellation scheduling delay and end-to-end cancellation latency are retained separately in stress-results.json. No admission was released with work still active. Threads still cannot provide hard process-style interruption.

500 deterministic malformed jobs were refused. New adversarial tests also cover malformed/duplicate-key JSON, forbidden callback fields, hostile objects/subclasses, number/negation/entity/source/schema/variable/code/tool mutations, privacy/route stops, cache UNKNOWN, cancellation, readmission and metadata content blindness.

One preliminary complete-path attempt stopped after a roughly 23-minute host/tool observation pause. The disposable mock journal retained a BETA_INTERNAL_ERROR/STOP; exact cause is not established. That interrupted window is not represented as a completed qualifying run. All preliminary observations and its journal are retained. Final runs checkpoint metadata after each 25 requests and use a scoped Windows automatic-sleep prevention request, released at exit; no persistent power configuration or display lock setting changes. No long final sample is removed, normalized, or replaced by a fixed adjustment.

## Verification and readiness

Tests passed: **1928**. Tests failed: **0**. Skipped: 0. This is 1902 Python and 26 frontend tests, counting each distinct test once. Targeted reruns are not added. Tests/stress were run separately from latency qualification.

470 retention checks passed, 0 failed. Frozen RC1 and Beta.1 pins, Beta.2 revision-2 operational source/archive pins, Gemini classifier bytes, live flags, revocation and ledgers are retained. Lifetime reservations remain $0.30568923; live provider calls added: 0. Configuration still uses 500 ms, 65,000 input tokens and the unchanged spending caps. Gemini UNKNOWN still selects NO_OP.

Trusted internal classification: YES (owned, closed kernel)  
In-process path approved: NO; process isolation retained  
500 ms latency gate: FAIL  
Cache-accounting blocker: OPEN  
Tests passed: 1928  
Tests failed: 0  
RC1 changed: NO

**OPTIMIZATION BETA: BLOCKED BY LATENCY**

Tranche 2 remains NOT READY. No release/deployment or optimization activation is authorized by this investigation. All measured counts/prices in this study are mock TEST DATA, not Gemini billing, cache calibration or customer savings evidence.

Generated UTC: 2026-09-27T15:43:08.510077+00:00
