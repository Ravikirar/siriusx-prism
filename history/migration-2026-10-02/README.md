# Windows app migration — 2 October 2026

This archive contains the Nimbus Browser profile, Fire PDF and Fire PDF Developer settings, 7 unique PDFs from their recent-file lists, and the current SiriusX Prism project (26001 files). It works with the same or a different Windows account name.

## Restore on the new Windows computer

1. Keep this ZIP private. Extract the entire archive into a folder you control, such as Documents. Keep the original ZIP as a backup.
2. Install Nimbus Browser and Fire PDF on the new computer, then close both apps. Close SiriusX Prism if open.
3. In PowerShell, go to this extracted folder and run `powershell -ExecutionPolicy Bypass -File .\restore.ps1 -Apply`. The script backs up any existing Nimbus and Fire PDF profile folders in your Documents folder before copying. It copies the included PDFs to `Documents\Fire PDF Migrated` and updates Fire PDF's recent-file paths to that location.
4. Open Nimbus and Fire PDF. Check bookmarks, history, settings, and PDFs. Sign in again where needed: Windows-protected browser cookies and saved passwords may not work on a different machine or account.
5. For SiriusX Prism, open `data\siriusx_prism\project` in Codex. Read `CLAUDE.md` and the included `siriusx_prior_transfer\START_HERE.md`. The current project is newer than that prior handoff. Existing virtual environments and absolute-path launchers may need rebuilding or path changes. Do not replay live provider requests from old scripts. Supply current API keys separately on the new computer; no credential file is intentionally included.

The archive contains data and project files, not Windows app installers, the Codex chat database, or running processes. The original SiriusX chat is `codex://threads/01a0db97-2685-7411-885e-9153b1758ce0`.

## Verify before restoring

Run `powershell -ExecutionPolicy Bypass -File .\verify.ps1` from this folder. It checks every file against `manifest.json`. Any reported mismatch means the extracted copy should not be used.

Known inaccessible source items skipped during packaging: 225. The exact paths and reasons are in `manifest.json`. The authoritative SiriusX spend ledger was captured using SQLite's online backup API and checked for integrity.
