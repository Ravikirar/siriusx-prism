# AGENTS.md — start here

This file is the single source of instructions for any AI agent (Claude, Codex, Gemini, Copilot, Cursor and others) or human developer working in this repository. `CLAUDE.md`, `GEMINI.md` and `.github/copilot-instructions.md` all point here. If something in another file disagrees with this one, this file wins, except where the owner gives newer instructions directly.

## What this is

**SiriusX Prism** is a desktop app for Windows (macOS planned). People use it with their own Google Gemini or Inception API key. Its one optimization: when the documents a user attaches contain exact copies, Prism sends one copy. It does that only after the provider's own token counter proves the saving. Every request is checked against hard spending limits before it is sent. There is no SiriusX server; everything stays on the user's computer.

- Owner: Avinash Kumar (SiriusXAI). Product page (planned): https://siriusxai.com/prism
- Current version: **1.0.0**, code-complete, not yet released. See [`docs/STATUS.md`](docs/STATUS.md) for what is done and what is open.
- Why the app is shaped this way: [`docs/DECISIONS.md`](docs/DECISIONS.md). How we got here (twelve betas): [`docs/HISTORY.md`](docs/HISTORY.md).

## Read in this order

1. This file.
2. [`docs/STATUS.md`](docs/STATUS.md): current state, open tasks, known issues.
3. [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md): modules, request flow, data, safety gates.
4. [`docs/DECISIONS.md`](docs/DECISIONS.md) before changing behaviour, prices or thresholds.
5. `history/` only when you need evidence from the beta era (read-only archive; see [`history/README.md`](history/README.md)).

## Repository map

| Path | What it is |
|---|---|
| `src/siriusx_prism/` | The app: engine, ledger, provider clients, settings, key vault, pywebview bridge (`api.py`) and the HTML/CSS/JS interface (`ui/`). |
| `vendor/siriusx_optimizer/` | The SiriusX Context Optimizer core from the beta era: planner, verified transforms and the supervised worker processes. Treat it as a vendored library and change it only with a test. Its `gateway/` server is not used or packaged. |
| `tests/` | Pytest suite. Every provider is mocked, so tests never touch the network. |
| `packaging/` | PyInstaller spec, Inno Setup installer script, Windows build script, icon and version-info writer. |
| `requirements/windows.lock` | Hash-pinned dependencies for the Windows build (valid for Python 3.12 and 3.13). |
| `.github/workflows/build.yml` | CI: build, test and package on Windows, with a draft release on `v*` tags. |
| `docs/` | Status, architecture, decisions, history, owner setup and live-check guide. |
| `history/` | **Read-only** archive of the beta-era project (Sept–Oct 2026): sources, reports, checkpoint trail. Do not edit, run or import it. |

## Setup and commands

```bash
python -m venv .venv && . .venv/bin/activate        # Windows: .venv\Scripts\activate
python -m pip install -e ".[dev]"                     # Python 3.12 or 3.13
python -m pytest                                      # whole suite, offline, ~1 min
python -m siriusx_prism --self-test                   # offline end-to-end self-test with fake providers
python -m siriusx_prism                               # run the app (needs pywebview + a GUI; Windows needs WebView2)
```

- UI review without the app: open `src/siriusx_prism/ui/index.html?demo` in a browser. Demo mode (`ui/mock.js`) uses sample data and never activates inside the real app.
- Windows release build: `packaging\build-windows.ps1`, or double-click `Build-Windows.cmd`. Needs Python 3.12/3.13 and Inno Setup 6 (`winget install JRSoftware.InnoSetup`). Output goes to `dist\release\`.
- Lint: `ruff check src tests --select E,F,W,B --ignore E501,B905`.

Before you finish any change: the full test suite and `--self-test` pass, lint is clean, and `node --check src/siriusx_prism/ui/app.js` passes if you touched the UI.

## Hard rules

These protect real money and real users. Do not relax them without the owner's explicit, written approval in the conversation or issue you are working from.

1. **No live provider calls** to Google or Inception from an agent session or test without the owner's separate authorization for that specific run. Tests use mocks (`tests/conftest.py`). The owner runs live checks himself; see `docs/OWNER-SETUP.md`.
2. **Never commit, print, log or store API keys.** The app keeps keys in memory or the OS credential store (`keys.py`), never in files. Do not ask for keys in chat. Do not reuse a key that appeared in an old conversation.
3. **No automatic retries** of billable requests. A failure that might still have been billed keeps its spending reservation.
4. **Spending limits are checked before dispatch** (`ledger.reserve`). Don't add a code path that sends a request without a reservation.
5. **Optimization stays fail-closed.** Only exact duplicates are removed, only on qualified models (currently `gemini-3.8-flash`), only when every gate in `optimizer.py` passes, and only when the provider's reported prompt tokens equal the counted ones afterwards. Unknown cache state means **NO_OP**. Do not lower the thresholds (2,000 tokens, 15%, 3,300-token window, 500 ms, money floors) or qualify a new model without new live matched-pair evidence approved by the owner.
6. **Prices are data with sources.** When you update `models.py`, cite the provider's official page and the date you checked in `PRICES_CHECKED`, and update the tests in `tests/test_release.py`.
7. **Network allowlist.** The app may contact only the hosts in `http.ALLOWED_HOSTS`. Adding a host is a privacy change: update `PRIVACY.md` and get the owner's approval.
8. **The UI's Content Security Policy forbids inline scripts and styles.** Set widths and similar values through the CSSOM (`element.style.x = …`), never `style="…"` attributes.
9. **`history/` is a frozen record.** Don't modify it, and never run the disabled launchers in it (`*.cmd.disabled`, `*.ps1.disabled`). They made live, billable calls with the beta's credentials flow.
10. **Customer-facing changes need the owner's approval before going live.** That covers releases, the website and download links. Preparing drafts, branches and draft releases is fine.

## Working conventions

- Keep changes small and tested; add a test for every behaviour change or fix.
- Write user-facing text plainly, from the user's side of the screen. Errors say what happened and what to do (`errors.py` holds the messages).
- Version lives in `src/siriusx_prism/__init__.py` (`__version__`, `DISPLAY_VERSION`) and `pyproject.toml`. Bump both, and add a section to `CHANGELOG.md`.
- Commit messages: imperative summary line; mention user-visible effects.
- When you finish a piece of work, update `docs/STATUS.md` (what changed, what's open) so the next agent starts from the truth. Record any decision that changes behaviour in `docs/DECISIONS.md`, with the date and your reason.
