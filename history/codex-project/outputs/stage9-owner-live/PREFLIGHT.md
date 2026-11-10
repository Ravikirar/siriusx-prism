# Stage 9 owner-local preflight — blocked before live traffic

Revision-5 Beta.2 and frozen RC1 wheels were installed offline into `installed/`.
The revision-5 wheel hash matches its release identity. The packaged dashboard
and qualified gateway modules are present. Port 8191 is free. No provider call
or deployment occurred in this preflight.

The retained `outputs/siriusx-beta/run` state remains authoritative. Its
configured lifetime and per-request caps are $1.00 and $0.02. Privacy and
route flags are allowed, but the operator controls remain intentionally closed:
shutdown=true, live_approved=false, optimization_enabled=false. The existing
client allowlist covers the older `SMALL_*`, `MEDIUM_*`, and `LARGE_*` synthetic
cases; it does not authorize a general owner prompt.

The packaged qualified gateway accepts only fixed `SYN-02`, `SYN-03`,
`SYN-05`, `SYN-06`, `SYN-08`, and `SYN-09` requests with the body shape
`{"case": "SYN-05", "stream": false}`. It does not accept a normal
`messages` payload. Stage 9 explicitly prohibits synthetic beta workloads,
Beta.2 policy changes, and new features. Therefore there is no permitted
live smoke request for this artifact. Runtime Gemini credential entry was not
requested, the gateway was not started, and no request was dispatched.

The owner explicitly chose to keep Stage 9 blocked rather than permit a
one-time synthetic exception. Live approval and optimization remain false;
shutdown remains true. Read-only preflight verified the artifact hash, parent
ledger pin, configured caps, packaged dashboard, Gemini 3.8 Flash profile,
circuit-breaker presence, and privacy/route flags. Twenty existing telemetry
rows passed a sensitive-field/key-pattern scan. No qualified-route client is
enrolled in the retained authentication store. The provider credential was
not accessed or validated.

The Stage 8 packaged-wheel mock smoke previously passed health, dashboard
packaging, optimization/fallback controls, circuit breaker, local HTTP
startup/shutdown, and rollback. Those are offline checks and do not satisfy
the Stage 9 live-request requirement. Provider credential validity and
post-request telemetry remain unverified.

To continue with a genuine owner request, a separately authorized release
must accept that request shape. This revision-5 build remains installed but
closed. No safety or economic threshold was changed.
