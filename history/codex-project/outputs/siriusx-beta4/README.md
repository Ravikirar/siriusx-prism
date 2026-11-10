# SiriusX Prism 0.1.0-beta.4 private-user overlay

This overlay keeps frozen RC1, Beta.2, and Beta.3 code unchanged. It adds an explicit UUID client allowlist, per-client authenticated metadata, per-client request admission, content-blind operational events, and provider-usage cost estimates. The shared $1 staging ceiling, reservations, Gemini-only model, privacy rules, optimizer gates, worker isolation, and no-retry behavior are inherited unchanged.

The operator must enroll each allowed client with the existing verifier-backed `AuthStore` and supply the allowlisted UUIDs when constructing `PrivateBetaService`. The API binds only to an operator-selected private address; this package does not deploy or authorize external traffic by itself. The `/beta/metadata` response is scoped to the bearer-token client and omits the global spend ledger.

Provider usage cost is an estimate, not an invoice. `reconcile` accepts an operator-supplied daily invoice total and returns `MATCH`, `VARIANCE`, or `INCOMPLETE_USAGE`; missing usage or provider failures prevent a claimed match. Additional model cache applicability remains unqualified, so UNKNOWN continues to select NO_OP.
