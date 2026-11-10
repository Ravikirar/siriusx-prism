# STAGING_REPORT_RC1

CONTROLLED STAGING GATE: NOT PASSED

Phase: NO_OP_PARITY. Stop reason: HTTP_ERROR.

| Measurement | Result |
|---|---|
| Provider tested | OPENAI |
| Model tested | gpt-4.1-mini-2025-04-14 |
| Number of real provider requests in this run | 1 |
| Cumulative provider attempts against cap | 1 |
| Charged or reserved USD across runs | 0.0067584 |
| Direct baseline cost USD | 0 |
| SiriusX provider cost USD | 0 |
| Paired observed cost difference USD | 0 |
| Gross attributable optimizer savings USD | 0 (NO_OP only) |
| Compressor/model routing cost USD | 0 (disabled) |
| Infrastructure and dollar latency overhead | Unpriced; no all-in net value claim |
| Attributable optimizer net savings USD | 0 before unpriced overhead |
| Token reduction | 0 |
| Direct cache-hit requests | 0 |
| SiriusX cache-hit requests | 0 |
| Mean latency delta ms | Unavailable |
| P95 latency delta ms (nearest rank) | Unavailable |
| Quality regressions | 0 |
| Fallback count | 0; NO_OP path has no optimizer/evaluator callbacks |
| Errors | 1 |
| Privacy violations observed | 0 |
| Tool/streaming failures | 0 |

Costs use observed provider usage and configurable rates, not an invoice. Direct-first execution warms the provider cache; observed price differences do not prove optimizer savings. Cache experiments use separate synthetic prefixes. TTFT is measured only for streamed content/tool deltas; nonstream TTFT is unavailable. Prediction errors are in metadata receipts and reflect the frozen CLI's heuristic tokenizer, cache probability 0, and 512-token output estimate.

RC1 remains immutable. It has no candidate producer or OpenAI RAG serializer in its shipped launcher; its bundled dashboard is mock data. Real dedupe, cache-hit probability calibration, exact optimization overhead observation, and the final benign request remain gated. Any application remedy must be separately versioned 0.1.0-rc.2. This report does not declare RC1 publicly production-ready.

Only derived records are retained. Raw requests/responses and Authorization headers are not written. Synthetic corpus is separate. External staging dashboard reads validated metadata only. Gateway logs are disabled. Provider-side retention is separate; store=false is sent, and organization controls must be checked.

Preparation/regression evidence remains in PREPARATION_VERIFICATION.json, REGRESSION_RESULTS.json and LOCAL_DEPLOYMENT_PROBES.json. Quality PASS/WARN/FAIL here describes deterministic corpus output checks; the NO_OP path skips a representation transformation evaluator.
