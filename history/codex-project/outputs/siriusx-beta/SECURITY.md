# SiriusX security boundaries

The privacy gate runs before request inspection or provider dispatch. BLOCKED or UNKNOWN privacy, a forbidden route, or a failed policy check always stops forwarding. User bypass and optimizer/evaluator failures cannot override that gate. Raw fallback is permitted only while the original route remains privacy-allowed.

Supervised synchronous callbacks run in bounded, one-shot spawn workers. Startup creates an empty warm pool; requests lease workers within fixed deadlines. Timeout, cancellation, crash, and shutdown terminate/reap workers. Nested, lambda, and otherwise unisolatable callbacks are rejected. A callback never executes synchronously in the gateway as a failure fallback.

This isolation contains hangs and crashes. It is **not a hostile-code sandbox**. Spawn workers inherit ambient OS environment and same-user filesystem permissions. Execute only trusted plugins; do not treat this as a VM, container, or permission boundary for malicious code. Keep unrelated secrets out of the parent environment. RC1 has no provider-key environment setting: the caller supplies Authorization per request, and only the parent gateway passes it to the authorized upstream provider. Cross-provider credentials require explicit separate authorization through the existing integration API.

Health/version endpoints expose fixed status and release metadata, not configuration, raw environment, filenames, headers, or worker arguments. Production logs use fixed structured operational fields and disable access logs and tracebacks. The image contains no keys or .env. Registry files use fixed endpoints without credentials, query parameters, or fragments. TLS termination and authentication in front of the dashboard are deployment responsibilities; Compose binds the host port to loopback.

The packaged dashboard displays synthetic TEST DATA and a strict metadata view model. It has no prompt/output inspector, uploads, credential inputs, embeddings, or browser persistence. Metadata telemetry is disabled by default. Enabled sinks still reject sensitive fields and arbitrary string values using the existing schema; they do not silently sanitize customer content.

The upstream provider ultimately receives the content routed to it. SiriusX's lack of persistence does not determine provider retention, billing, privacy terms, or remote logging. Container resource exhaustion may terminate the service; it cannot authorize a forbidden route. Run one ASGI process per container and scale containers horizontally to avoid multiplying warm pools.

## Reporting vulnerabilities

RC1 runtime security closure passed for the exact reviewed linux/amd64 image and shipped callbacks; see dist/DEPENDENCY_SECURITY_ASSESSMENT.md and dist/RELEASE_MANIFEST.json. The complete raw scan remains visible, including 12 high/critical rows with evidence-backed dispositions. Unused OS packages were removed; no interpreter/application/native dependency version was upgraded. Any new SQL/database integration, custom plugin, dependency, privilege or mount configuration requires fresh review. The repeatable gate blocks changed facts and unknown findings. This assessment does not authorize deployment.

PRIVATE REPORTING ADDRESS: **placeholder — project owner must supply a monitored security contact before public release**. Do not publish customer prompts, keys, request bodies, or sensitive reproduction data in public issues. Provide affected version, fixed metadata error codes, and a synthetic reproduction. No external publication or production deployment is authorized by this RC build.
