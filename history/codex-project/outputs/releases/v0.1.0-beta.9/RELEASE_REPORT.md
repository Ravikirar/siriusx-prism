# SiriusX Prism 0.1.0-beta.9 owner Windows build

The owner gateway's repeated 502 was caused by an Inception completion shape,
not by a 30-second network timeout. A direct owner-equivalent request returned
HTTP 200 in 1,306.7 ms with `finish_reason=length`, null visible content, and
509 completion tokens under the 512-token cap. The earlier 128-token direct
request also returned HTTP 200 with no visible content; its response metadata
was not retained because that diagnostic runner stopped before writing it.

[Inception's chat-completion API](https://docs.inceptionlabs.ai/api-reference/chat/create-a-chat-completion)
(retrieved 2026-09-30) documents that `max_completion_tokens` includes hidden
reasoning tokens and that `reasoning_effort=instant` is supported. Beta.9 applies
that mode to the Inception owner route without raising the completion budget or
spend reservation. Exhausted-budget responses remain rejected as controlled
upstream failures with metadata-only diagnostics. No automatic retry was added.

The Windows EXE provides a local owner prompt and response UI. The provider
key is entered once in a masked field and stays in process memory. Raw request
and response content is not written by the app. Inception remains NO_OP because
its cache and economics are unqualified. The existing privacy, route, spend,
circuit-breaker and no-retry controls remain active. The package carries the
owner's current metadata-only ledger snapshot, so moving it to another device
does not start a zero-spend ledger.

Offline gate: 1,820 Python tests passed, 0 failed before the owner activation
addition; its focused tests passed afterward. Sixteen frontend tests passed;
Beta.9 mypy and Ruff passed; the final windowed EXE self-test passed; text and
source credential-pattern scan passed. Beta.8 source hashes still match its
release identity. Frozen releases were not changed.

After the owner explicitly approved the bounded diagnostic, a direct
instant-mode request returned HTTP 200, visible text, `finish_reason=stop`,
and 85 completion tokens in 1,416.3 ms. The first owner attempt stopped before
dispatch because all four retained identities were revoked. After separate
owner approval, Beta.9 reactivated one existing identity, preserving its spend
history and invalidating its old token, then made exactly one matching owner
generation call. It passed with HTTP 200, NO_OP, 12 original and 12 forwarded
input tokens, privacy PASS, secret scan PASS, and zero retries. Provider latency
was 1,442.4 ms; total owner-service latency was 1,784.1 ms. The shared lifetime
ledger retained $0.35107948 of its $1 ceiling. No frozen release changed.

This verifies the Beta.9 owner-service live route. The packaged desktop EXE
has passed an offline self-test; it has not itself made a live provider call.
Inception cache and economic qualification remain unresolved, so the owner
route selects NO_OP. The build is for owner-local use, not public deployment.
