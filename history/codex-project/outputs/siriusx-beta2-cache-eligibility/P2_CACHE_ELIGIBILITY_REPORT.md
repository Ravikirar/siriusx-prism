# SiriusX Prism Beta.2 — P2 cache eligibility evidence

P2 CACHE ELIGIBILITY: BLOCKED BY PROVIDER EVIDENCE

Reviewed 2026-09-27. Provider: Gemini. Exact calibrated model: `gemini-3.1-flash-lite`. Service: Gemini Developer API, native `v1beta` Generate Content. Official implicit-cache minimum T: **not established for this exact model/service by the reviewed documentation**.

The successful calibration records this model in `../staging-gemini-economics-rc1/run/live-calibration-verification.json`; its five DIRECT counts were all 2,584. The later nine-pair study used the same model (`../staging-gemini-dedup-rc1/ECONOMIC_PROOF_REPORT.md`). Repeatable input accounting does not establish cache ineligibility.

## Official evidence

All references were retrieved 2026-09-27; dates below are the pages' displayed update dates.

| Official source | Updated UTC | Finding |
|---|---|---|
| [Generate Content caching](https://ai.google.dev/gemini-api/docs/generate-content/caching) | 2026-09-11 | Implicit caching applies by default to Gemini 2.5 and newer. Its model-specific minimum table omits Gemini 3.1 Flash-Lite. Explicit caches must be created and referenced. |
| [Exact model reference](https://ai.google.dev/gemini-api/docs/models/gemini-3.1-flash-lite) | 2026-07-21 | Confirms the stable model ID and caching support, but supplies no implicit-cache minimum. |
| [Generate Content REST reference](https://ai.google.dev/api/generate-content) | 2026-09-23 | Request `cachedContent` references an explicit cache. Response `usageMetadata.cachedContentTokenCount` reports cached tokens; other accounting fields include `promptTokenCount`, `candidatesTokenCount`, `thoughtsTokenCount`, `totalTokenCount`. |
| [Model page's linked caching guide](https://ai.google.dev/gemini-api/docs/caching) | 2026-09-02 | Covers Interactions, including `previous_interaction_id` and `usage.total_cached_tokens`; its minimum table also omits the calibrated model. This service differs from the existing native adapter. |

No threshold was borrowed from another model, a context-window limit, Vertex/Enterprise service documentation, a preview model, or community observations. A missing threshold is not evidence that caching is unsupported.

## Adapter and policy

Static inspection of `../siriusx-beta2/siriusx_beta2/fixtures.py:native` and `provider.py` confirms the closed synthetic requests do not reference `cachedContent` or an Interactions/stateful mechanism. There were no new live observations. Removing explicit cache references alone cannot rule out implicit caching.

The existing Gemini rule therefore stays `UNKNOWN => NO_OP`. No provider-specific `BELOW_PROVIDER_CACHE_MINIMUM` activation was added without T. Operational Beta.2 and RC1 source are unchanged. External/custom callbacks retain supervised process isolation.

The 500 ms gate and economic floors remain unchanged: at least 2,000 duplicate tokens, 15% duplicates, $0.0005/5% provider gross saving and $0.00025/3% modelled net saving. Execution cost, both count reservations, output bound and latency penalty remain included. Configured prices are retained snapshots, not new authoritative price claims.

## Requested cohort and boundary status

Synthetic original-token target (85–90% of T): **unavailable until T is documented**. Real-model tests at T−2, T−1, T, T+1 and T+2 cannot be instantiated honestly. Existing mock boundary tests remain TEST DATA; they do not authorize the live Gemini profile.

| Duplicate density | Original tokens | Forwarded tokens | Cache state | Expected net saving | Cohort P95 | Eligible |
|---|---|---|---|---|---|---|
| 20% | Not established | Not established | UNKNOWN | Not established | Not measured | NO |
| 30% | Not established | Not established | UNKNOWN | Not established | Not measured | NO |
| 40% | Not established | Not established | UNKNOWN | Not established | Not measured | NO |

These are blocked cohort requirements, not measured cases. No six-request live tranche was prepared or authorized. No higher-threshold model was activated: the conditional next step requires an established current-model threshold and failed below-threshold economics, neither of which has been determined. Same-credential availability has not been assumed.

Any future cohort must first obtain exact-model/service minimum evidence and pass native `countTokens` on the complete ORIGINAL outbound request. An estimate is insufficient. Explicit or stateful cache use disqualifies this rule; original tokens at or above T without other evidence stay UNKNOWN. Evidence failure retains NO_OP. No live generation is authorized by this report.

## Targeted verification

**279 passed; 0 failed; 0 skipped**, one targeted run. Evidence: `targeted-tests.xml`. Added 20 offline negative-evidence checks for arbitrary observed sizes, missing capabilities, unknown model, explicit cached content, malformed usage, and rejection of potentially profitable uncached counterfactuals. Other targeted tests exercise cache metadata, mock boundaries, provider registry lookup, unchanged economics/latency gates, full integrity, fallback and privacy STOP. No full regression suite or new benchmark ran at this blocked milestone.

P1's existing representative P95 results remain medium 220.710 ms, large 308.494 ms, very-large 376.310 ms. These are historical offline measurements, not P2 cohort predictions. Its 2,017-test full-suite result and evidence remain unchanged in `../PRIVATE_BETA_REMEDIATION_REPORT.md` and `../siriusx-beta2-integrity-remediation/`.

New live provider operations: **0**. Lifetime estimated/reserved spend remains **$0.30568923**, within the existing $1 cap. Optimization and live approval remain OFF; shutdown remains ON. No deployment.

RC1 changed: **NO**. Frozen source/archive and operational Beta.2 pins, P1 report, policy, controls and ledger are checked in `retention-verification.json`.

TRANCHE 2 OPTIMIZATION PRE-FLIGHT: NOT READY

P2 CACHE ELIGIBILITY: BLOCKED BY PROVIDER EVIDENCE
