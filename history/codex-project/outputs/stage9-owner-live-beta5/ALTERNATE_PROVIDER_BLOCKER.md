# Alternate-provider owner smoke — pre-dispatch finding

The pinned SiriusX Prism 0.1.0-beta.5 owner gateway is Gemini-only. Its inherited request adapter accepts `gemini-3.8-flash` and rejects `mercury-2.5` with `BETA_INVALID_REQUEST` / HTTP 400 at **request validation**, before provider dispatch. Its owner service then uses Gemini-native `countTokens` and Gemini generation endpoints. The existing Inception integration is a separate RC1 staging profile for public synthetic payloads; it cannot be presented as a Beta.5 normal-owner request path.

Classification: **PRISM PROVIDER PATH** — alternate route unavailable in the pinned owner release. This is not evidence of Inception availability or a network failure. Provider generations sent for this alternate smoke: **0**. Gemini was not retried. No application code, frozen release, policy, spend ledger, or credential was changed or used.

A normal owner smoke through Inception requires a separately versioned, explicitly privacy-allowed owner route, with its own adapter, model/capability validation, accounting and no-retry controls. The existing synthetic-only staging route must not silently receive owner content. No such route is enabled by this diagnostic.
