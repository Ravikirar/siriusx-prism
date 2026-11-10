# Proven beta.1 performance issues — documented before beta.2 edits

No frozen RC1 core defect is changed. 300 mocked ASGI requests all completed NO_OP with quality PASS, using real authentication, frozen one-shot supervision, SQLite reservation commits and journal fsync. Zero provider/network traffic. Policy remains unchanged.

Measured combined local P95: 934.639 ms, above 500 ms. This proves a local performance issue independently of live countTokens network waits. Auth P95 399.350 ms is retained at identical scrypt strength.

The beta.1 path launches the isolated transform/evaluator worker and a second native count even though UNKNOWN cache impact already excludes deduplication. This is unnecessary work after a hard eligibility restriction. The planner/privacy/route/auth/spend gates must remain. Frozen guard rechecks are not removed.

A completed zero-work coroutine combined with Starlette disconnect probing reproduced 58–71 ms of watcher finalization wait. The watcher sleeps 50 ms after a consumed cancellation even when its stop event is already set. beta.2 will wait on that stop event with the same polling deadline, preserving cancellation and eliminating the sleep tail.

Telemetry P95 is a few ms; it is included in full local completion. Generation-window subtraction excludes ordinary generation latency but includes auxiliary native-count waits; historical stages cannot be inferred from missing trace fields. No historical numbers will be normalized.

UNVERIFIED CAPABILITY DATA: beta.1 worker uses cache_minimum_tokens=1,048,576, the context-window size. Official reviewed model docs do not establish this as a cache minimum. It must never be promoted to proof of cache-ineligibility. The parent conservative gate prevented acceptance; frozen RC1 and beta.1 remain untouched. beta.2 planner treats cache evidence as UNKNOWN and never uses that value to permit optimization.

Scope of approved beta.2 change: early cache-UNKNOWN NO_OP planning, no redundant transform worker or candidate count, same required original native count/spend controls/output quality, event-based disconnect cleanup, and separate version/telemetry labels. No live deployment, strategy enablement, price change or threshold change.
