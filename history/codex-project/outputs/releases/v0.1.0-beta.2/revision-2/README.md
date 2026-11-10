# SiriusX Prism 0.1.0-beta.2 — offline revision 2

Prepared and verified, not deployed. Both latency and cache-accounting gates
remain BLOCKED. No Tranche 2 or live traffic is approved. Preserve existing
shutdown/revocation controls and the authoritative retained beta.1 ledger.

This snapshot adds formal cache classification, closed metadata, conditional
uncached accounting and the same-parameter scrypt backend. It requires the
unchanged frozen RC1 core. Pinned optional dependencies are listed in the
archive; they were tested in isolated storage, not installed into RC1.

The prior Beta.2 archive and identity in the parent directory are preserved.
This archive and RELEASE_IDENTITY.json identify the second offline revision.
Read ../../../PRIVATE_BETA_REMEDIATION_REPORT.md and the stage/qualification
evidence under ../../../siriusx-beta2-remediation/. Mock cache rules never
authorize live Gemini deduplication. No credentials or real run state are
included. This is not a production or deployable readiness declaration.
