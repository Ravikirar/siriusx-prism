# SiriusX Prism privacy

SiriusX Prism is a desktop app. It has no SiriusXAI account, server or analytics.

**What leaves your computer**

- Your prompt, any instructions you set, and attached document text go to the AI provider you pick (Google Gemini or Inception), with your API key, when you press Send. For Gemini, Prism first asks Google's free `countTokens` endpoint how large the request is.
- Saving an API key makes one small check request to that provider.
- If update checks are on, Prism downloads one small public file, `https://siriusxai.com/downloads/siriusx-prism/latest.json`. It sends nothing about you.

Nothing else is sent. Prism contacts only `generativelanguage.googleapis.com`, `api.inceptionlabs.ai` and `siriusxai.com`.

**What stays on your computer** (in `%LOCALAPPDATA%\SiriusX Prism`)

- `settings.json`: your limits and preferences.
- `prism.sqlite3`: one row per request with model, token counts, estimated cost, savings and status. Prompts and answers are saved only if you turn on "Save prompts and answers". By default this is off.
- API keys are never written to these files. With "Remember on this PC" they are stored in Windows Credential Manager. Otherwise they are kept in memory until Prism closes.

Provider error messages are never stored. Settings has buttons to delete saved text or all history. Uninstalling keeps this folder; delete it yourself to remove everything.

How Google and Inception handle your requests is governed by their own terms and privacy policies.
