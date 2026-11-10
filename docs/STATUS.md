# Status

_Last updated: 10 November 2026._

## Where things stand

**SiriusX Prism 1.0.0 is code-complete and not yet released.**

- Verified offline, on Linux with Python 3.12 and 3.13: the 35-test suite, `--self-test`, lint, a JavaScript syntax check, and screenshots of every view in demo mode with no console errors.
- Not built or tested on Windows yet. No release has been published.
- The owner reviewed an interactive UI demo on 8 Nov 2026.
  - His comment was "Very simple and minimum design". It is **unresolved** whether he wants a richer, more premium look or an even more minimal one. Ask before redesigning.
  - His saved general preference leans to premium, Aurora-gradient visuals: light pastel mesh with white cards.

## Open tasks (in order)

1. **Design direction:** confirm with the owner (see above), update `ui/`, and re-review with the demo.
2. **Windows build:** run `packaging/build-windows.ps1` (or CI). Check that the installer and the packaged `--self-test` work on a real Windows 10/11 machine: per-user install, WebView2 bootstrap, single instance, keys in Credential Manager.
3. **macOS build:** requested by the owner, as an unsigned "Preview" like ScanDel.
   - Needs a `packaging/build-macos.sh` (PyInstaller `.app` plus a `.dmg`) and a CI job.
   - UI text that says "Windows Credential Manager" must become platform-aware (macOS Keychain).
   - `keyring` already supports the Keychain.
4. **Owner live check:** one Gemini 3.8 Flash request with duplicate removal and one Mercury 3 request, run by the owner with his own keys, following `docs/OWNER-SETUP.md`. No retries. Record the outcome here.
5. **Website:** add a SiriusX Prism page to siriusxai.com (repo `Ravikirar/siriusxai-website`), a homepage card, download routes on the `firepdf-web` Worker (repo `Ravikirar/New-Fire-PDF`), and `https://siriusxai.com/downloads/siriusx-prism/latest.json` for update checks. These go live only after owner approval.
6. **License review:** `LICENSE.txt` is a drafted freeware licence that hasn't been reviewed by a lawyer. The owner should review it before public release.
7. **Code signing:** deliberately skipped for now. Without it, Windows SmartScreen will warn on download. CI already signs if the `SIGN_PFX_BASE64` and `SIGN_PFX_PASSWORD` secrets are set.

## Owner's own data (not in this repo)

- **Beta spend ledgers** stay on the owner's PC.
  - Beta campaign ledger: `outputs/siriusx-beta/run/spend.sqlite3` in the migration archive, $0.42866773 including the shared $0.20914973 staging baseline.
  - Owner-app ledger: `%LOCALAPPDATA%\SiriusXPrism\state\spend.sqlite3`, $0.41695723.
  - Combined, de-duplicated: **$0.63647523**, verified with `legacy.py` on 8 Nov 2026. The owner chose to treat this as one shared $1 all-time cap on his own copy.
- **Migration archive:** `D:\Data transferred\Windows_App_Migration_2026-10-02\…` must stay untouched.
- **Working copy:** `D:\Data transferred\SiriusX-Prism-work\public-app` on the owner's PC.

## Known limitations

- Only Gemini 3.8 Flash is qualified for duplicate removal. Other models are sent unchanged.
- The saving applies only to small requests (up to about 3,300 tokens) whose attached documents repeat exactly. Larger requests may already be discounted by Google's implicit caching, so Prism leaves them alone. Per-request savings are fractions of a cent.
- Mercury 2.5 may be retired by Inception: a third-party tracker says 15 Nov 2026, and Inception's docs don't say. Mercury 3 is the default.
- Gemini prices increase on 1 Dec 2026 (4 Argon) and 1 Jan 2027 (3.8/3.6 Flash). Both are in `models.py`; re-check them before each release.
- Costs are estimates from token counts and configured prices, not invoices.
