# SiriusX Context Optimizer RC1

A self-hostable provider-agnostic LLM context/inference optimization gateway. Its existing core includes an economic strategy planner, provider/cache-aware costs, privacy and quality gates, deterministic fallback, metadata-only telemetry APIs, tool integrity, byte-safe streaming, and supervised callback isolation.

RC1 adds packaging, a production static dashboard artifact, typed environment configuration, liveness/readiness/version endpoints, a pinned non-root container, local Compose configuration, release manifest, dependency locks, artifact checks, and CI. Release identity comes from one authoritative Python version; Python distribution metadata normalizes the semantic `0.1.0-rc.1` spelling to PEP 440 `0.1.0rc1`.

The prior cross-platform gate passed 1,434 Python and 15 dashboard tests on Windows Python 3.12.14 and Ubuntu 26.04.1/Python 3.14.4. Linux spawn/forkserver lifecycle testing and 100 success/timeout/crash groups reproduced no orphan or zombie workers. Current source, installed-artifact, container, security, and reproducibility results are recorded in AUDIT.md and RELEASE_MANIFEST.json; prior results are not presented as evidence of the new artifact.

The RC source suite contains 1,462 tests and the dashboard suite contains 16. Fresh wheel-only environments run 24 integration checks per platform. Container verification runs those 24 checks at both 512 MiB/1 CPU and 256 MiB/0.5 CPU, plus eight container tests covering real mock-provider HTTP/SSE, 20 restart cycles, active/idle shutdown, resource exhaustion and secret-safe configuration failure. Consult the manifest for the final artifact's actual results.

Packaging exposed a spawn bootstrap defect: importing the ASGI runtime at console-script module scope could consume the worker startup deadline. The installed launcher now defers that import until main runs. Worker startup/execution deadlines, callback isolation and frozen request routing rules are unchanged. Verification uses the same minimal bootstrap pattern without dropping assertions or changing test deadlines.

**Security closure and the local release candidate gate passed for the exact reviewed image.** The same-family minimal runtime removes 72 unused OS packages while preserving the original Python/application/native payload. Raw high/critical counts remain 2/10, all classified with evidence. The 1,570 final security-phase test executions passed, plus 20 lifecycle cycles and seven forensic request probes. See the manifest/assessment for scope, residual configuration risks and exact image identity. No deployment or publication is authorized.

## Known limitations

- Callback isolation contains hangs/crashes but is not hostile-code sandboxing. Spawn workers inherit ambient OS environment; only trusted plugins are supported.
- The production launcher uses conservative empty candidate estimates and NO_OP unless an integration supplies trusted candidates/adapters through the existing Python API. Feature flags permit strategies but do not fabricate estimates, safe chunk authorizations, native compaction, or a paid compressor.
- Dashboard data remains synthetic TEST DATA. Metadata sinks are opt-in for existing typed producers; no automatic request tracing or production dashboard telemetry adapter is added.
- Prior Linux browser validation was unavailable. New verification status is recorded separately.
- The Python 3.14 return-in-finally warning and Starlette/httpx TestClient deprecation remain documented cleanup items.
- The source was supplied without Git metadata; the build records a null commit, dirty/unversioned flag, and source SHA256 rather than inventing a commit.
- A private vulnerability reporting contact remains an owner-supplied placeholder.

No unsupported savings claims, external publication, or production deployment are part of RC1.
