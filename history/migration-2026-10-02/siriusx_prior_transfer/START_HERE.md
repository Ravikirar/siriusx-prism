# SiriusX Prism laptop transfer — 2026-09-28

Extract the complete ZIP into a private folder on the new laptop. Do not run an old live launcher. The archive root contains these instructions; `project/` contains the original workspace. No provider API key or Codex account credential is intentionally exported.

1. Run `python verify_transfer.py` from the extracted archive root (Python 3.12+). It verifies every included file against its SHA-256 manifest and checks the authoritative budget and shutdown controls without making network calls.
2. In Codex on the new laptop, open the extracted `project` folder and paste the complete contents of `RESUME_PROMPT.txt`. The same account does not move the local project files; use this archive even if the old chat is visible.
3. Read `HANDOFF.md`, then `project/CLAUDE.md` and `project/outputs/OPTIMIZED_MINI_TRANCHE_REPORT.md`. The latest checkpoint takes precedence over older READY instructions.
4. Retain this ZIP and `ARCHIVE_SHA256.txt` separately as your untouched backup. Keep the original laptop's files until verification succeeds. Review `EXPORT_COVERAGE.json` for any excluded temporary directories or sensitive files.

## Current result

**FIRST LIVE OPTIMIZATION: BLOCKED BY PROVIDER AVAILABILITY.**

Matched live pairs A/B passed deterministic exact deduplication, native usage/body/model parity, streaming and quality/integrity. Pair C DIRECT returned HTTP 503; optimized C was never sent. The run stopped without retries. Original A and current C failed DIRECT evidence and full holds are preserved.

Combined mini-tranche: six attempts of seven authorized, four successful generations of six planned, two completed pairs. Finishing a fresh matched C pair requires two additional attempts and exceeds the remaining single attempt. No further traffic, retry, cap change, deployment or larger tranche is currently authorized.

Authoritative ledger: `project/outputs/siriusx-beta/run/spend.sqlite3`. Historical parent: `project/outputs/STAGING_BUDGET_LEDGER.json`. Lifetime conservative hold: **$0.37399798 / $1**, including both failed generation holds. Do not create a fresh ledger on the new machine.

Frozen RC1, Beta.2 policy, thresholds and disabled live controls are unchanged. UNKNOWN cache still means NO_OP. Cache economics remain UNVERIFIED. Keys must be supplied again through a separately approved hidden local prompt if future live traffic is authorized; do not copy them from old messages.

## Environment on the new laptop

The archive includes the old dependency directories and Windows virtual environment for completeness. Virtual environments and compiled Windows modules are machine-specific; do not assume the copied environment runs on another laptop or OS. Build a new Python 3.12 environment outside frozen source, using the retained Windows/Linux lock files under `project/outputs/siriusx/requirements/` and Beta.2 pins under `project/outputs/siriusx-beta2/requirements-beta2.txt`. `ORIGINAL_RUNTIME.json` records the old runtime versions.

For example, from the extracted root on Windows:

```powershell
py -3.12 -m venv restore-runtime
& .\restore-runtime\Scripts\python.exe -m pip install --require-hashes -r .\project\outputs\siriusx\requirements\dev-windows.lock
& .\restore-runtime\Scripts\python.exe -m pip install -r .\project\outputs\siriusx-beta2\requirements-beta2.txt
```

These optional installation commands download dependencies; they do not make provider requests. Keep frozen files untouched. Existing launchers may contain the old absolute path or old `.venv` location; do not edit/replay them to bypass a checkpoint. A future authorized operation needs a separate launcher for the new environment, retaining the ledger and original controls.

ZIP does not carry Windows ACLs or running processes. Keep the extracted files in your private user directory; restore appropriate local access protections before any service use. Old PID files are historical evidence, not processes to resume. This transfer does not authorize deployment or production readiness.

## Conversation continuity

`project/CLAUDE.md` preserves the accumulated checkpoint trail. `TASK_TRAIL.md` records the major requests, and `requirements/` includes available user-supplied pasted task documents. This is a file-based handoff, not a full export/import of the Codex chat database. If the original chat is unavailable, a new chat can continue from the supplied resume prompt and evidence. Global account credentials, unrelated conversations and provider keys are outside this export.
