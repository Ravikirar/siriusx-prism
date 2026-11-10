# SiriusX owner workflow preference

When an API credential is needed for an authorized test, first use a valid credential already available to the runtime. Do not repeat clipboard or hidden-terminal handoff loops. If reasonable attempts cannot obtain a usable credential, ask the owner directly to provide a key before treating the test as blocked by credentials. Do not report a test failure merely because the key handoff failed.

Never print, log, commit, or write API keys to project files or reports. Do not assume a previously disclosed key is still valid: the earlier Gemini key in this chat was later rotated. Respect per-task limits on provider calls, retries, spend, and frozen releases.
