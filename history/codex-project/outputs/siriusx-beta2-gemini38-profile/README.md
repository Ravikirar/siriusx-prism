# Gemini 3.8 Flash — separate beta calibration profile

Read [P2_GEMINI38_REPORT.md](P2_GEMINI38_REPORT.md) and `status.json` first.

The live calibration is **STOPPED** and cannot be replayed. Six NO_OP generations passed; the seventh attempt returned a provider HTTP error. The HTTP status was not retained and must not be guessed. Three identical initial DIRECT requests all reported 3,984 native input tokens. One complete DIRECT/SiriusX streaming pair passed. Full nine-generation parity/streaming calibration remains UNVERIFIED. No retries or optimized generations ran.

The shared budget gained 14 provider reservations / $0.04193875; lifetime reserved total is $0.34762798 within $1. All failed/uncertain reservations remain. Historical ledgers and live beta controls stay unchanged. RC1 and operational Beta.2 source remain frozen.

`prism_gemini38_profile.py` defines the new registry and documented 4,096 boundary. `calibration.py` invokes the real frozen gateway pipeline for NO_OP, uses the fixed native adapter, and validates input/body/model/quality/SSE parity. It does not expose a listener or enable live optimization. `native_protocol.py` is the retained Beta.2 parser copied with only the expected model ID changed. `cohort.py` preserves the fixture actually sent; its 3,984 measured tokens are too near the boundary for the requested optimization cohort. `safe_cohort.py` is a smaller, unexecuted draft; its provider counts remain unknown. The report builder only inspects metadata and generates synthetic projections in memory.

The optimization gate remains **BLOCKED BY ECONOMICS**: 20–40% duplication below 4,096 cannot satisfy the retained 2,000 duplicate-token floor, and even optimistic avoided input cost cannot cover the retained count reservations. No six-request optimization tranche is prepared or approved. A future manually approved calibration continuation would not remove this economic blocker.

`Run Gemini 3.8 calibration.cmd` was used once for a hidden local key entry. Do not rerun it: the stopped journal deliberately prevents replay. Do not reset its state or the shared ledger. No key exists in these files, arguments or environment.

Targeted verification: 243 distinct tests passed, 0 failed, 0 skipped; no full suite or latency benchmark was rerun. Details and current source pins are in `status.json` and `EVIDENCE_MANIFEST.json`. P1's independent latency evidence remains unchanged.
