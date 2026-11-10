# Provider availability runbook (P1-1)

Scope: SiriusX Prism owner-local and later private-user Gemini traffic. This is an operational procedure, not an automatic retry policy or a change to RC1, Beta.2, or Beta.3.

## Detect and classify

- Record only route, model, HTTP status when present, timeout/transport stage, elapsed time, provider request ID when present, and the opaque Prism request ID. Do not retain prompts, responses, API keys, authorization headers, or exception messages containing payload data.
- A DIRECT provider HTTP 429/5xx is `PROVIDER_UNAVAILABLE`; a DNS/connect/TLS/write/headers/body timeout without an HTTP status is `TRANSPORT_FAILURE` with its exact stage. Neither is an optimizer or quality failure.
- A Prism 504 from a provider operation is not evidence that the optimizer is at fault. Compare with a separately authorized DIRECT diagnostic before proposing a Prism timeout change.

## Contain

1. Preserve the original attempt and its spend reservation. Do not infer a refund from a timeout or missing usage. Keep the shared $1 ceiling, per-request reservation, and parent ledger pin.
2. Do not automatically retry a failed generation. Do not send the optimized counterpart when its matching DIRECT baseline fails.
3. Obey the existing breaker: stop the tranche at three consecutive provider failures or four failures within the last ten generation operations. A breaker-open request cannot dispatch to the provider.
4. A privacy or forbidden-route STOP remains STOP regardless of provider availability. Never raw-forward after a privacy block.

## Resume

- The operator reviews metadata-only evidence and explicitly authorizes the exact next attempt, its workload, and its remaining budget. A manual continuation is a new reserved attempt; it never erases the failed attempt.
- Confirm provider route, privacy controls, remaining spend, and breaker state before dispatch. If those checks fail, keep dispatch off.
- Do not change frozen release code or timeout policy based on a single provider 503. Escalate a reproducible Prism-only failure separately with direct/Prism timing evidence.

## Current evidence

The Stage 9 owner smoke returned Prism HTTP 504 after a Gemini generation response-header timeout. Its separately authorized DIRECT diagnostic subsequently returned Gemini HTTP 503 in 1.67 seconds. This establishes current provider unavailability, not a proven Beta.3 timeout defect. No retry or second Prism request followed; owner-local dispatch was restored off.
