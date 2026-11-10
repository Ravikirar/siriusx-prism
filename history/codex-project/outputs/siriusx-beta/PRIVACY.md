# SiriusX privacy and retention

By default, SiriusX permits operational metadata only: bucketed timestamp, fixed process component, log severity, and fixed event code. Request telemetry persistence is disabled (`SIRIUSX_TELEMETRY_ENABLED=false`). No database, persistent volume, or request trace is required. The host/container logging system may retain the permitted operational log lines.

SiriusX does not persist prompts, model outputs, uploaded content, documents, provider keys, Authorization headers, embeddings, or semantic fingerprints. Analysis and transformations inspect content ephemerally in memory during active calls. Request bodies, optimized forms, and streaming bytes exist transiently in gateway/worker memory and ephemeral IPC pipes. Zero application retention means no application persistence; it does not mean zero in-memory exposure.

With explicit metadata telemetry enablement, the existing TelemetryRecord schema retains opaque IDs, coarse token/document/latency buckets, provider/model labels, strategy/reason/fallback enums, cache/quality status, rounded cost estimates, and version labels. Nested sensitive fields reject the whole write. The JSON-line sink writes only accepted metadata. RC1 configures the sink for existing typed telemetry producers; the gateway does not add automatic request tracing or invent observations. A production telemetry/dashboard adapter remains outside this release.

The RC1 dashboard and `/api/metadata` display synthetic TEST DATA only. Exact synthetic token counts do not expand the production telemetry schema. No content inspector can be enabled by hosted configuration.

Privacy BLOCKED or UNKNOWN and forbidden routes STOP before forwarding. Optimization/evaluation failure may raw-forward the original request only when the original provider route remains permitted. A failed optimized representation is never sent. A provider receiving the original or optimized request has its own retention policy, which customers must assess separately.

Credentials are supplied in each caller's Authorization header, live in request memory, and are passed only to the permitted upstream exchange. They never enter telemetry, process argv, image layers, dashboard, or health responses. Spawn workers retain ambient environment access: minimize secrets in the service environment and run only trusted extension code. Disable swap/core dumps or apply host controls if protection against host-level memory capture is required.
