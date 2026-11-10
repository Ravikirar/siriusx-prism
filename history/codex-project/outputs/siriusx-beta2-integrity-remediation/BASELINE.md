# Preserved baseline before evaluator changes

All 1,800 completed final samples retained, including slow/deadline/fallback samples. No normalization. Ordinary median; P95 nearest rank. Missing component samples are counted, never zero-filled. Quantiles are not additive.

## MEDIUM / isolated (300 samples)

| Stage | Measured | Median ms | P95 ms |
|---|---:|---:|---:|
| Duplicate transform | 299 | 3.243 | 8.692 |
| Worker startup/lease | 300 | 189.014 | 945.308 |
| Serialization + IPC | 299 | 1.089 | 2.562 |
| Integrity/evaluation | 299 | 93.178 | 230.116 |
| Token recount | 299 | 18.187 | 31.222 |
| Post-transform repricing | 299 | 14.591 | 25.072 |
| Final policy/pre-dispatch checks | 300 | 13.358 | 17.977 |
| Authentication (baseline work) | 300 | 117.238 | 169.447 |
| TOTAL pre-provider path | 300 | 625.414 | 1600.563 |
| TOTAL including telemetry | 300 | 628.123 | 1604.090 |

## MEDIUM / trusted (300 samples)

| Stage | Measured | Median ms | P95 ms |
|---|---:|---:|---:|
| Duplicate transform | 300 | 4.949 | 6.808 |
| Worker startup/lease | 300 | 0.000 | 0.000 |
| Serialization + IPC | 300 | 0.000 | 0.000 |
| Integrity/evaluation | 300 | 173.862 | 191.345 |
| Token recount | 300 | 58.706 | 64.451 |
| Post-transform repricing | 300 | 15.615 | 20.687 |
| Final policy/pre-dispatch checks | 300 | 15.830 | 19.375 |
| Authentication (baseline work) | 300 | 144.606 | 159.661 |
| TOTAL pre-provider path | 300 | 567.361 | 631.462 |
| TOTAL including telemetry | 300 | 571.643 | 635.585 |

## LARGE / isolated (300 samples)

| Stage | Measured | Median ms | P95 ms |
|---|---:|---:|---:|
| Duplicate transform | 298 | 12.748 | 20.817 |
| Worker startup/lease | 300 | 0.224 | 120.414 |
| Serialization + IPC | 298 | 2.476 | 4.689 |
| Integrity/evaluation | 298 | 518.510 | 609.136 |
| Token recount | 298 | 28.367 | 59.910 |
| Post-transform repricing | 298 | 17.839 | 25.953 |
| Final policy/pre-dispatch checks | 300 | 15.389 | 19.500 |
| Authentication (baseline work) | 300 | 150.137 | 179.980 |
| TOTAL pre-provider path | 300 | 1169.302 | 1350.795 |
| TOTAL including telemetry | 300 | 1173.439 | 1354.225 |

## LARGE / trusted (300 samples)

| Stage | Measured | Median ms | P95 ms |
|---|---:|---:|---:|
| Duplicate transform | 300 | 12.416 | 16.095 |
| Worker startup/lease | 300 | 0.000 | 0.000 |
| Serialization + IPC | 300 | 0.000 | 0.000 |
| Integrity/evaluation | 300 | 422.903 | 488.715 |
| Token recount | 300 | 65.381 | 73.422 |
| Post-transform repricing | 300 | 3.227 | 10.319 |
| Final policy/pre-dispatch checks | 300 | 15.492 | 19.732 |
| Authentication (baseline work) | 300 | 143.563 | 164.497 |
| TOTAL pre-provider path | 300 | 887.679 | 1004.459 |
| TOTAL including telemetry | 300 | 890.827 | 1006.528 |

## VERY_LARGE / isolated (300 samples)

| Stage | Measured | Median ms | P95 ms |
|---|---:|---:|---:|
| Duplicate transform | 296 | 19.427 | 30.845 |
| Worker startup/lease | 300 | 0.047 | 0.080 |
| Serialization + IPC | 296 | 3.297 | 5.883 |
| Integrity/evaluation | 296 | 723.133 | 837.694 |
| Token recount | 296 | 33.466 | 43.385 |
| Post-transform repricing | 296 | 17.078 | 24.333 |
| Final policy/pre-dispatch checks | 300 | 15.025 | 19.317 |
| Authentication (baseline work) | 300 | 145.990 | 172.222 |
| TOTAL pre-provider path | 300 | 1502.594 | 1723.211 |
| TOTAL including telemetry | 300 | 1506.262 | 1727.743 |

## VERY_LARGE / trusted (300 samples)

| Stage | Measured | Median ms | P95 ms |
|---|---:|---:|---:|
| Duplicate transform | 300 | 18.597 | 27.155 |
| Worker startup/lease | 300 | 0.000 | 0.000 |
| Serialization + IPC | 300 | 0.000 | 0.000 |
| Integrity/evaluation | 300 | 629.778 | 750.445 |
| Token recount | 300 | 69.827 | 79.331 |
| Post-transform repricing | 300 | 3.138 | 4.586 |
| Final policy/pre-dispatch checks | 300 | 15.095 | 19.996 |
| Authentication (baseline work) | 300 | 143.702 | 168.112 |
| TOTAL pre-provider path | 300 | 1173.709 | 1340.421 |
| TOTAL including telemetry | 300 | 1177.744 | 1343.890 |

Top three contributors: worker lease/startup, integrity/evaluation, authentication plus durable policy/spend dispatch checks. Byte serialization/IPC and duplicate removal are small. Startup and evaluator costs vary across runs; use per-run/cohort maxima for the release gate, not averaged P95.

The experimental in-process candidate remains rejected; process isolation stays intact.

## Additional worker startup/import and execution context detail

Quantiles below distinguish an already-ready lease from module loading after the lease.

| Cohort | Component | Median ms | P95 ms |
|---|---|---:|---:|
| MEDIUM | worker_module_load_wait | 0.296 | 1.392 |
| MEDIUM | process_ipc_overhead | 202.634 | 963.684 |
| MEDIUM | child_context_setup | 27.302 | 65.110 |
| MEDIUM | worker_execution | 144.554 | 349.784 |
| LARGE | worker_module_load_wait | 0.527 | 1.191 |
| LARGE | process_ipc_overhead | 25.188 | 135.174 |
| LARGE | child_context_setup | 110.518 | 143.404 |
| LARGE | worker_execution | 749.089 | 866.388 |
| VERY_LARGE | worker_module_load_wait | 0.566 | 1.629 |
| VERY_LARGE | process_ipc_overhead | 22.191 | 28.638 |
| VERY_LARGE | child_context_setup | 182.783 | 223.689 |
| VERY_LARGE | worker_execution | 1076.833 | 1214.507 |
