# Inception usage repeatability finding

The six-request diagnostic completed successfully. All six response-quality checks passed, and all six outgoing request bodies matched the same synthetic reference in memory. The exact frozen RC1 image also previously passed 22 offline request-body preservation checks.

| Sample | Route | Reported input | Reported cached subset | Reported completion | Quality |
|---|---|---|---|---|---|
| 1 | DIRECT | 2312 | 0 | 5 | PASS |
| 2 | SIRIUSX | 2331 | 0 | 5 | PASS |
| 3 | DIRECT | 2355 | 0 | 5 | PASS |
| 4 | SIRIUSX | 2272 | 0 | 3 | PASS |
| 5 | DIRECT | 2302 | 0 | 4 | PASS |
| 6 | SIRIUSX | 2331 | 760 | 5 | PASS |

Direct input counts were 2312, 2355 and 2302. Gateway counts were 2331, 2272 and 2331. This demonstrates variability in reported input usage within each route for identical synthetic request bodies. It does not establish why the provider varies those counts or whether billing is incorrect. The observed cache hit of 760 tokens is a subset of input usage and is charged at the configured cached-input rate once.

The prior exact input-count parity condition cannot distinguish this variability from a gateway transformation. No criterion has been relaxed, no optimization has been enabled, and the overall controlled staging gate remains NOT PASSED. There is no evidence here of raw request mutation by SiriusX. Provider input accounting and cache behavior require calibration before token differences are used to claim optimizer savings.

Current cumulative ledger: 34 attempts and $0.01224805 charged or conservatively reserved, including the retained prior OpenAI reservation. These are configured-rate estimates/reservations, not a provider invoice or verified promotional-credit deduction. No paid calls were made while preparing this finding.

## Proposed question for Inception support

For mercury-2.5, byte-identical synthetic chat request bodies produced different usage.prompt_tokens values on repeated direct calls (2312, 2355, 2302). Parameters were reasoning_effort=instant, temperature=0.5, max_completion_tokens=128 and diffusing=false. Direct Accept was application/json. Gateway samples also varied (2331, 2272, 2331), with cached usage 0, 0, 760.

Are prompt_tokens exact request-token counts, or do they include variable server-added context, estimation or other processing? Are cached counts included in prompt_tokens as documented, and are these reported totals the authoritative billing basis? What cache eligibility/retention guarantees apply to this model?

This is a prepared metadata-only question; it has not been sent. No prompt, response, provider request identifier, API key or content fingerprint is included.

## Remaining work

Confirm provider accounting semantics. Then distinguish request-byte/output parity from usage calibration in external staging validation, with explicit uncertainty rather than attributing provider count changes to optimization. Continue streaming and cache measurements only under the existing caps. Any candidate producer, provider-native RAG adapter or application changes must be isolated in RC2, preserving frozen privacy and fallback rules. The final benign request remains gated.
