# SiriusX Prism 0.1.0-beta.3 — owner-local gateway

This overlay accepts validated owner Chat Completions requests at
`POST /v1/chat/completions`. It depends on the frozen RC1 package and
qualified Beta.2 revision-5 overlay. The only optimization it can execute is
exact retrieved-document deduplication after the existing cache, economics,
worker-capacity, integrity, and latency gates pass. Other permitted requests
use NO_OP. Privacy or route prohibition stops the request.

The packaged launcher binds to `127.0.0.1` and has no live-enable switch.
Durable controls default to `live_approved=false`; the owner must explicitly
activate the retained local control state before a real provider dispatch.
The dedicated Gemini key is accepted by a hidden `--key-prompt` at runtime
and is never included in the package or configuration files. No live provider
requests are part of this release build.

The gateway records only fixed metadata fields in `metadata-beta3.jsonl`.
It does not retain prompts, completions, credentials, or request hashes.
