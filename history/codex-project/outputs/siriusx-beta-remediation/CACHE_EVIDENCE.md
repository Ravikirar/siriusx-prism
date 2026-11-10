# Exact-profile cache evidence review

No provider requests were made. The configured native Gemini Developer API
profile is gemini-3.1-flash-lite. All 20 Tranche 1 classifications remain
UNKNOWN. No verified request-level implicit-cache disable or exact-profile
minimum was found in the reviewed evidence. Missing cachedContentTokenCount,
a nonce, store=false, a short local token estimate and zero observed hits do
not prove a request cannot lose future cache benefit.

- [Exact model documentation](https://ai.google.dev/gemini-api/docs/models/gemini-3.1-flash-lite)
  states caching support and a 1,048,576 context window. The context window is
  not a cache eligibility minimum.
- [Gemini context caching](https://ai.google.dev/gemini-api/docs/generate-content/caching)
  describes automatic implicit caching. Its reviewed minimum table omits the
  exact 3.1 Flash Lite profile. Minima for other models cannot be inherited.
- [Native request API](https://ai.google.dev/api/generate-content) provides
  explicit cachedContent referencing. Omitting that field does not disable
  implicit caching.
- [Data retention controls](https://ai.google.dev/gemini-api/docs/zdr) distinguishes
  state controls and implicit caching. store=false is not proof of no cache.
- [Firebase caching documentation](https://firebase.google.com/docs/ai-logic/context-caching?hl=en)
  describes a Flash-family minimum in a different service integration. That
  generic statement cannot authorize changing this calibrated exact-profile
  Developer API classification. Even a hypothetical sub-1,024-token request
  could not satisfy the existing 2,000 duplicate-token minimum.

beta.1 uses 1,048,576 as a capability cache minimum inside its worker. This is
unverified capability data, not evidence; the conservative parent cache gate
prevented acceptance. Neither frozen RC1 nor beta.1 was edited. beta.2 supplies
an unspecified local cache minimum and withholds all transformation candidates
under UNKNOWN. No potentially false local estimate authorizes optimization.

`cache_preflight.py` is an offline evidence demonstration, not a runtime cache
policy or provider adapter. It illustrates matched, verified cache-unsupported
providers, verified request cache disable, and exact threshold proof using
explicitly marked TEST DATA. Those signals would permit NOT_APPLICABLE or
CACHE_INELIGIBLE only for the matching provider/model/service. It never supplies
them for real Gemini. Unique content and lack of a reusable stable prefix alone
are insufficient here: the configured profile has implicit caching, repeated
synthetic evidence and reusable system/tools. 20/30% cohorts are offline only.

There are **zero real provably cache-ineligible cases** and **zero real
NOT_APPLICABLE cases**. The final gate remains blocked. A future live tranche
must first obtain trustworthy provider capability/cache accounting evidence or
use an independently calibrated provider with verified cache absence; this
remediation does neither and approves no additional traffic.

