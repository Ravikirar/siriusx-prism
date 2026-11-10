# P2 final preflight: counts only

Run `Run count-only preflight.cmd` once, then enter the Gemini key at the hidden
local prompt. Do not paste the key into chat, arguments, a file or environment.

The harness sends ONLY the exact public synthetic original/transformed payloads
to native `models.countTokens`. It performs no generations. Successful count
observations can revise the fixture size/density, bounded to three versions per
nominal case and 18 total counting operations. Every revision stays in metadata.
An API/timeout/protocol failure stops immediately; no automatic retry/replay.

It reuses the retained beta spend/admission/attempt ledger, recording count
operations at zero inference dollars. Existing $1 and all other caps, 2,000-token
removal floor, economic floors, 500 ms ceiling and UNKNOWN => NO_OP remain.
No global controls are enabled, no deployment occurs and RC1 is untouched.

Actual native receipts control qualification. Heuristic counts cannot pass it.
`run/state.json`, `run/operations.json` and `run/budget.json` contain metadata only.
Refresh `build_report.py` after the run and read `P2_FINAL_PREFLIGHT_REPORT.md`.
The key prompt alone is not a completed calibration or READY result.

Offline regression tests use the existing pytest venv, workspace temporary paths
and the PYTHONPATH list in `run-counts.ps1`. Historical private ledger reads may
require host access; never reset its permissions/data to get a test to pass.
