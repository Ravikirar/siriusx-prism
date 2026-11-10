# SiriusX Prism

A private, bring-your-own-key Windows desktop app for Google Gemini and Inception Mercury. When the documents you attach repeat exactly, Prism sends one copy. It does this only after the provider's own token counter confirms the saving.

- Homepage: https://siriusxai.com/prism
- What changed: [CHANGELOG.md](CHANGELOG.md) · Privacy: [PRIVACY.md](PRIVACY.md) · Security: [SECURITY.md](SECURITY.md)

## Requirements

- Windows 10 version 1809 or later, or Windows 11, 64-bit.
- Microsoft Edge WebView2 Runtime. It's built into Windows 11; the installer adds it if it's missing.
- Your own API key from [Google AI Studio](https://aistudio.google.com/apikey) or [Inception](https://platform.inceptionlabs.ai/).

## How optimization works

Prism changes a request only if all of these hold. Otherwise it sends the request unchanged (`NO_OP`).

1. The model is qualified for duplicate removal. Today that is Gemini 3.8 Flash, qualified on live matched pairs during the beta.
2. Two or more attached documents are exact copies (same name and text). Documents marked protected are never removed.
3. Google's `countTokens` puts the request below Google's implicit-cache minimum, and no cache reference is present. Larger requests may already be cached by Google, so Prism leaves them unchanged.
4. Removing the copies saves at least 2,000 tokens and 15% of the request, and the saving clears money floors after Prism's own processing cost.
5. A separate worker process does the removal in under 500 ms, and the result passes integrity checks.
6. After the answer arrives, Google's reported prompt tokens must equal the counted ones. If they don't, Prism pauses optimization for that model until you turn it back on.

## Build

On Windows with Python 3.12 or 3.13 and Inno Setup 6 installed (`winget install JRSoftware.InnoSetup`):

```powershell
powershell -ExecutionPolicy Bypass -File packaging\build-windows.ps1
```

The script installs hash-pinned dependencies from `requirements\windows.lock` and runs the tests with mock providers. It then builds the app with PyInstaller, runs the packaged offline self-test (`SiriusXPrism.exe --self-test`) and builds the installer. It finishes by writing `dist\release\` with the installer, a portable ZIP, `SHA256SUMS.txt` and `latest.json`.

GitHub Actions (`.github/workflows/build.yml`) runs the same script on every pull request. On `v*` tags it also creates a draft release. If `SIGN_PFX_BASE64` and `SIGN_PFX_PASSWORD` secrets are set, the executables are code-signed.

Development on any OS:

```bash
python -m pip install -e ".[dev]"
python -m pytest
python -m siriusx_prism --self-test
```

To review the interface in a browser, open `src/siriusx_prism/ui/index.html?demo`. Demo mode uses fake data and never runs inside the app.

## Layout

AI agents and new developers: start with [AGENTS.md](AGENTS.md).


- `src/siriusx_prism/`: the app (engine, ledger, provider clients, settings, key vault, UI).
- `vendor/siriusx_optimizer/`: the SiriusX Context Optimizer core (planner, transform verification, supervised workers). Its gateway server isn't used or packaged.
- `packaging/`: PyInstaller spec, installer script, build script and icon.
- `docs/`: status, architecture, decisions, history, and the owner's migration and live-check guide (`OWNER-SETUP.md`).
- `history/`: a read-only archive of the beta-era project, kept as evidence.

Copyright © 2026 Avinash Kumar (SiriusXAI). See [LICENSE.txt](LICENSE.txt).
