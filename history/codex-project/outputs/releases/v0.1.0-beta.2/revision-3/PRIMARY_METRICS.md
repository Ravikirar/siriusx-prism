# Frozen SiriusX Prism primary metrics

| Metric | Definition |
|---|---|
| Provider input tokens avoided | DIRECT provider-reported input tokens minus optimized provider-reported input tokens, for completed matched pairs only. |
| Provider gross dollar saving | Avoided provider input cost at the configured applicable input price and cache state; exclude incomplete pairs. Distinguish this estimate from an invoice. |
| Modeled net dollar saving | Expected baseline cost minus optimized provider cost, execution cost, latency penalty and modeled quality-loss cost. Do not double-count cache loss. |
| Optimization latency | Time added by SiriusX before optimized provider dispatch, including final integrity and economic checks. Report distribution and policy breaches. |
| Quality regression rate | Completed optimized evaluations that fail protected quality/integrity checks divided by completed optimized evaluations. |
| NO_OP rate | Requests left unoptimized by the planner or a hard eligibility gate divided by admitted requests. |
| Provider failure rate | Provider 429/5xx and confirmed transport failures divided by attempted generation operations; retain unclassified failures separately. |
| Cache state distribution | Counts and proportions by CACHE_INELIGIBLE, CACHE_ELIGIBLE, CACHE_USED and UNKNOWN, based only on provider/model-specific evidence. |

The Stage 7 result must be labeled exactly as a cohort result: **“65.85%
aggregate input-token reduction in the completed controlled high-duplication
beta pairs.”** It must not be presented as a universal customer saving.
