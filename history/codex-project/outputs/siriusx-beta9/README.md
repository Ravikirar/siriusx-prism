# SiriusX Prism 0.1.0-beta.9 — owner desktop build

This separately versioned overlay leaves RC1 and Beta.2–Beta.8 unchanged.

The live diagnostic isolated a provider output-budget failure. Inception
returned HTTP 200 for the short owner prompt, but `finish_reason=length`,
`message.content=null`, and 509 completion tokens under a 512-token bound.
Inception documents that `max_completion_tokens` includes reasoning tokens
and supports `reasoning_effort=instant`:
https://docs.inceptionlabs.ai/api-reference/chat/create-a-chat-completion
(retrieved 2026-09-30). Beta.9 uses that documented mode for the concise
Inception owner route. It does not increase the maximum output or reserve.
An exhausted output budget remains a controlled failure, never an empty
successful answer and never an automatic retry.

The Windows EXE is an owner-only local application. The provider key is entered
in a masked field and retained only until exit. Prompts and completions are
displayed in memory; telemetry remains metadata-only. The app chooses NO_OP
for Inception because its cache/economics are not qualified. Privacy, route,
spend, circuit breaker and one-attempt rules are inherited from the owner
service. No public server or paid billing is started. The retained owner state
the existing owner identity reactivated for the approved live smoke. The UI
also provides an explicit **Activate owner** action if local state has no active
owner. It rotates an existing identity's verifier, invalidates its old token,
and retains its spend history.

The packaged state retains the existing reservation ledger. On this computer,
the executable uses the existing owner state when available. On a transferred
computer, it seeds `%LOCALAPPDATA%/SiriusXPrism/state` once from the included
snapshot. Use only one active installation against a shared spending budget.

Run `SiriusXPrism.exe --self-test` for an offline packaged smoke. Launch
`SiriusXPrism.exe` to open the owner UI. One direct Inception instant-mode
request returned a visible answer with HTTP 200. After explicit owner approval,
the matching Beta.9 owner request also passed: HTTP 200, NO_OP, 12 original and
12 forwarded tokens, privacy PASS, secret scan PASS, and no retry. Provider
latency was 1,442.4 ms; total owner-service latency was 1,784.1 ms. The shared
ledger retained $0.35107948 of its $1 lifetime ceiling after this request.
No additional live request is required to use the packaged owner build.
