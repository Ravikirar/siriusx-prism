# Decisions

Newest first. Add an entry when you change behaviour, defaults, prices, thresholds or the release process. Give the date, the decision, the reason and the evidence.

## 2026-11-10 — One repository with the beta history archived
The app lives at the repository root. The beta-era project (Sept–Oct 2026, built with Codex) is kept read-only under `history/` so its evidence stays available. The following were excluded from that archive:
- SQLite ledgers and auth-verifier files
- binaries
- caches and installed package copies
- raw sample dumps over 200 KB

`history/EXCLUDED.md` lists them. One-click launchers that made billable calls were renamed `*.disabled`.

## 2026-11-08 — Free "Preview saving" for Gemini
Users and the owner's live check need to know whether duplicate removal will apply before paying for a request. `Engine.preview()` uses only Google's free `countTokens`.

## 2026-11-08 — Inception keys are not test-charged
Inception has no free key check, and a test generation would bill every user on key entry. Gemini keys are checked with free `countTokens`; Inception keys are verified by the first real request.

## 2026-11-08 — Optional all-time limit and read-only beta spending import
The owner wanted all earlier beta spending to count under one shared $1 cap on his copy. Beta ledgers are imported read-only: the file is copied, and rows are merged as a multiset union. The verified total is $0.63647523. Public users can ignore the feature; the limit is off by default.

## 2026-11-08 — Model catalog and prices refreshed
Checked on 8 Nov 2026 against the official pages: `aistudio.google.com/docs/pricing` and `docs.inceptionlabs.ai/get-started/models`.
- **Mercury 3** is the new Inception default, at list price $0.20/$0.02/$0.70 per 1M tokens. The launch discount isn't assumed.
- **Mercury 2.5** is corrected to $0.20/$0.02/$0.75.
- **Added:** Gemini 4 Argon, 3.6 Flash and 3.5 Flash-Lite.
- **Dropped:** 3.1 Flash-Lite, which is due to shut down.

## 2026-11-08 — Inception request fixes
- Temperature is clamped to 0.5–1, because Inception resets anything else.
- Mercury 3 sends `reasoning_effort: low`.
- Cached prompt tokens (`prompt_tokens_details.cached_tokens`) are billed at the cached rate. Malformed values fail closed.

## 2026-11-08 — Token-count mismatch only matters for optimized requests
Pass-through requests are billed from usage either way. Only `DEDUPLICATE` requests require reported prompt tokens to equal the counted ones, as on the qualified live pairs. A mismatch pauses optimization for that model.

## 2026-11-08 — Update checks use a manifest on siriusxai.com
The source repository is private, so GitHub's unauthenticated releases API can't be used. The app fetches `https://siriusxai.com/downloads/siriusx-prism/latest.json`, and only `siriusxai.com` download links are accepted.

## 2026-11-08 — Single instance
Two app instances racing on one ledger could each pass a limit check that the combined total would fail. A named mutex allows one window per user, and the installer uses the same `AppMutex`.

## 2026-11-08 — Public 1.0 is bring-your-own-key with fresh per-user state
Beta.12 bundled the owner's spend history, owner identity records and a path to the old PC. The public app starts empty in the user's own data folder; keys stay in memory or the OS credential store. The installer is per-user and needs no administrator rights. Distribution is a Windows installer plus a portable ZIP, linked from siriusxai.com. Code signing is skipped for now.

## 2026-11-07 — Rewrite instead of shipping Beta.12
Beta.12 was a Tkinter owner tool stacked on eleven overlay packages. The `public-app` rewrite consolidates the proven pieces into one package, `siriusx_prism`, and vendors the optimizer core. The rewrite's author is not recorded; the first commit preserves the draft as it was found.

## Inherited from the beta (Sept–Oct 2026), still binding
- Only exact duplicates are removed. Semantic compression, model routing and lossy pruning stay disabled: they could not be proven safe or economic.
- Gemini 3.8 Flash is qualified on live matched pairs; the evidence is in `history/codex-project/outputs/siriusx-optimized-*`.
  - Measured input reductions were about 65.8–67.8%, with quality and integrity PASS and optimization latency of 115–178 ms.
  - Cache economics were never verified. Requests at or above the implicit-cache minimum count as UNKNOWN and are sent unchanged (NO_OP).
- Inception economics were blocked by provider accounting, so Inception is pass-through only.
- No automatic retries. Failed billable attempts keep their reservations.
