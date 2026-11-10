# Architecture

## Process layout

```
SiriusXPrism.exe (PyInstaller, windowed)
├── pywebview window (WebView2 on Windows, WKWebView on macOS)
│     └── ui/index.html + app.js + app.css + markdown.js   ← talks only to window.pywebview.api
├── api.Api            bridge exposed to JavaScript; every method returns {..} or {"error": {...}}
│     └── engine.Engine  validation → limits → provider calls → optimizer → ledger
└── optimizer worker   separate supervised process (vendor/siriusx_optimizer/plugins), no network
```

`__main__.py` starts the app with a single-instance guard (named mutex `Local\SiriusXPrismSingleInstance`). `--self-test` runs `selftest.py` with fake providers and exits 0 or 1.

## Modules (`src/siriusx_prism/`)

| Module | Responsibility |
|---|---|
| `engine.py` | `Engine.send()` and `Engine.preview()`. Request validation and limits, the per-provider circuit breaker (pauses 5 minutes after repeated failures), the busy lock (one request at a time), Gemini and Inception send paths, cost settlement, warnings. |
| `optimizer.py` | Duplicate detection, cache-eligibility check, money/latency `quote()`, the supervised transform and integrity verification. All thresholds are constants at the top of the file. |
| `gemini.py` / `inception.py` | Provider wire formats: request building, `countTokens` (Gemini), strict response and usage parsing. Anything unexpected raises `RESPONSE_INVALID`. |
| `http.py` | The only network code: host allowlist, no redirects, bounded response size, timeouts, error classification. |
| `ledger.py` | SQLite (`prism.sqlite3`): `requests`, `operations`, `transcripts`, `meta`, `legacy_rows`, `legacy_sources`. `reserve()` does all limit checks in one `BEGIN IMMEDIATE` transaction; `settle()`/`fail()` finish a reservation. |
| `legacy.py` | Read-only import of SiriusX Prism beta spend ledgers (`spend.sqlite3`). Copies the file to a temporary folder first; multiset-union semantics so a snapshot and its successor never count twice. |
| `models.py` | Model catalog with dated price schedules and sources (`PRICES_CHECKED`), and which models are optimization-qualified. |
| `settings.py` | `settings.json` with validated limits, defaults per provider, custom prices, paused models. |
| `keys.py` | API keys in the OS credential store (`keyring`, service "SiriusX Prism") or in memory only. |
| `documents.py` | Reading attached files (text formats and PDF via `pypdf`) with size caps. |
| `updates.py` | Optional update check: GET `https://siriusxai.com/downloads/siriusx-prism/latest.json`. |
| `api.py` | pywebview bridge; file dialogs; CSV export; opening safe links only. |
| `errors.py` | `Code` enum and the plain-language message for each error. |
| `paths.py` | Data folder: `%LOCALAPPDATA%\SiriusX Prism` (Windows), `~/Library/Application Support/SiriusX Prism` (macOS); `SIRIUSX_PRISM_HOME` or a `portable.txt` beside the exe overrides it. |

## Request flow (`Engine.send`)

1. **Validate** the prompt, documents and model against size caps (`MAX_*` in `engine.py`).
2. **Breaker and busy checks.** One request at a time; a paused provider is refused immediately.
3. **Gemini only:** `countTokens` on the original request. This call is free.
4. **Optimization decision** (`optimizer.py`). Duplicate removal happens only if all of these hold:
   - the model is qualified and the user has optimization on, and the model isn't paused
   - there are at least 2 documents with exact duplicates (same name and text, not protected)
   - the original count is below the model's implicit-cache minimum (4,096 for Gemini 3.8 Flash), within the 3,300-token qualified window, with no cache reference
   - a second `countTokens` on the candidate shows at least 2,000 tokens and 15% removed
   - the `quote()` money floors are met after execution cost
   - the supervised transform finishes within 500 ms and passes integrity checks

   Otherwise the strategy is `NO_OP` and the original is sent unchanged.
5. **Reserve** the worst-case cost (forwarded input plus maximum output at the dated price) against the per-request, daily, monthly and optional all-time limits. Imported beta spending counts toward the all-time total.
6. **Generate** once, without retries. Parse strictly.
7. **Settle** the actual cost from the provider's usage report (Inception's cached prompt tokens are billed at the cached rate). For `DEDUPLICATE`, the reported prompt tokens must equal the counted ones; on a mismatch the request is flagged `ACCOUNTING` and optimization for that model is paused.
8. **Record** one `requests` row (counts, costs, savings, strategy, status). The transcript is saved only if the user enabled it.

`Engine.preview()` runs steps 1–4 with `countTokens` only and returns what step 4 decided, without generating or charging anything.

## UI (`src/siriusx_prism/ui/`)

Plain HTML, CSS and JavaScript with no framework and no remote assets. The CSP is `script-src 'self'`, with no inline scripts or styles. Views: Compose (with token beam and facts), History, Spend & savings (30-day chart), Settings (keys, limits, earlier spending, models and prices, privacy, updates), plus a welcome dialog. `mock.js` provides demo data only when the page is opened with `?demo` (or `window.PRISM_DEMO`) outside the app.

## Data on disk

`settings.json` and `prism.sqlite3` in the data folder; keys in the OS credential store. No other files are written. See `PRIVACY.md` for the user-facing description.
