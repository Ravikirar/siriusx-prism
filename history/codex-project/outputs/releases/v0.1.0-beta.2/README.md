# SiriusX Prism 0.1.0-beta.2 offline overlay

Prepared and tested, not deployed. Requires the unchanged frozen RC1 runtime.
No new container image, live traffic, optimization or tranche 2 approval.
Read ../../PRIVATE_BETA_REMEDIATION_REPORT.md before any continuation.
Cache evidence and measured local P95 still block optimization. The 500 ms
ceiling and all spend floors/caps are unchanged. Preserve the existing
siriusx-beta/run spend.sqlite3, auth, revoked tokens and shutdown controls.
Never reset a ledger merely to upgrade the version.

The archive contains operational source, public synthetic fixtures/tests and
metadata-only UI assets. No real credentials, run database, customer prompt
or provider output is included. RELEASE_IDENTITY.json pins source/evidence
hashes and the original frozen core image. It is not a production release.
