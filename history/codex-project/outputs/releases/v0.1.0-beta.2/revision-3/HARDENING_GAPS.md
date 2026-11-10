# Stage 8 production-readiness gaps

**P0 — required before any deployment (3)**

1. Integrate the qualified exact-dedupe path into a deployable Beta.2 gateway. The current operational gateway remains NO_OP under UNKNOWN cache; the successful Stage 7 path is a separate, fixed synthetic staging controller. Preserve every privacy, integrity, cache, economics, latency and fallback gate in the integration.
2. Make the release gate green. Twenty-four archived state-bound Python tests fail against later append-only evidence; mypy reports 61 errors and Ruff reports 63 findings in the checked Beta.2/Stage 7 sources. Isolate historical fixtures and resolve or formally retire those checks without weakening safety assertions.
3. Validate deployment configuration, secret handling and rollback against the target environment. Rotate any staging credential disclosed in chat before reuse. The new artifacts have not been deployed and contain no credential.

**P1 — required before external beta (3)**

1. Establish provider-availability operations for recurring HTTP 503s and circuit-breaker exits. Any retry policy requires separate design and authorization.
2. Validate rate limits and tenant isolation for external accounts beyond the controlled synthetic cohort.
3. Reconcile provider usage/billing and production observability before reporting customer dollar savings.

**P2 — can wait (1)**

1. Establish provider/model-specific cache applicability for additional profiles; retain UNKNOWN => NO_OP until each is evidenced.

**P3 — future improvement (0)**

No P3 work is required for this release-hardening gate.
