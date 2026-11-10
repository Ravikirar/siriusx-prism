# Stage 8 owner-local release gaps

Scope: the qualified synthetic owner-only local live test build. This is not
approval for external beta or deployment. Frozen RC1 and Beta.2 policy are
unchanged. No provider calls were made during the offline gate.

**P0 remaining: 0.** The qualified exact-dedupe path is packaged in the
Beta.2 overlay. The final regression, static, privacy/safety, credential
scan, installed-wheel gateway, local HTTP startup/shutdown, and previous
package/config rollback checks pass. The owner confirmed rotation of the
previously disclosed provider credential. The replacement credential was not
provided to this gate and is absent from source and generated reports; live
operation requires runtime secret injection.

**P1 remaining: 3. Deferred for owner-only local testing:**

1. Recurring provider 503 operations need a documented availability runbook.
   The existing circuit breaker and manual stop remain in force; no automatic
   retry is enabled. This can reduce availability but does not weaken privacy,
   integrity, or spend limits.
2. External-account rate-limit and tenant-isolation validation remains open.
   This build permits only the closed synthetic allowlist with authentication
   and bounded local admission. External tenants are not authorized.
3. Provider billing reconciliation and production observability remain open.
   Dollar values are modeled metadata, not customer invoice claims. The
   retained $1 staging cap and per-request limits remain unchanged.

**P2 remaining: 1.** Additional provider/model cache applicability is not
qualified. UNKNOWN continues to select NO_OP.

**P3 remaining: 0.**
