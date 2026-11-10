# Integrity/evaluation pass audit

Reference source and all original benchmark samples are preserved. This candidate
is a separate offline Beta.2 module; frozen RC1 and operational gateway are not
edited. No live feature or in-process execution path is enabled.

| Work | Reference passes | Candidate treatment |
|---|---|---|
| Original analysis | Worker context, executor precondition, final parent planner | Retained. Frozen preconditions remain independent; the parent uses a different native/provider count binding. |
| Transformed structure/tokenization | Worker planning projection and executor validation | Retained frozen heuristic counts; these are explicitly estimates, not native wire counts. |
| Native transformed count | One count dispatch after transform | Retained, once. Its returned value is reused by quote, final planner, reservations, telemetry and explanation. Local heuristic counts cannot replace provider framing. |
| Document identity | Context projection, executor transform, executor proof, integrity before/after distinct, final expected-output comparison | Immutable original unit-byte index plus TransformDelta; frozen executor proof retained. Exact original binding, fixed fields and unique-unit order prove the final canonical representation. No content hashes or normalization. |
| Protected prefix/content | Executor proof and independent integrity proof | Both frozen checks retained. Removing duplicate protected units still fails multiplicity checks. |
| Tool history | Precondition original graph; executor original/after graphs; integrity original/after graphs | Core graph already uses sets/dicts/deque in O(n). Snapshot validates original once; exact unchanged message/few-shot/tool bytes prove the after graph identical. Changed graphs use the frozen reference path. |
| Message arrays/flattening | Clones during projection, execution and integrity; both full canonical JSON representations | Original projection/immutable canonical snapshot once. Delta checks exact unaffected fixed fields; no new after reconstruction or message flattening for proven identical normalized data. Frozen clones/validation remain. |
| Numbers/dates/IDs | Regex extraction for both complete representations; numerical/date counters | For exact identical normalized bytes, counter equality follows by reflexivity, including values, signs, units and multiplicity. Extract protected fixed-field numeric/date metadata once; exact retained-unit bytes protect every evidence value. Changed text/request uses the unchanged evaluator. No new regex grammar. |
| Negations/modal constraints | Two full scans each; `_clauses` splits both and rescans clauses | Fixed-field markers/clauses once. Exact normalized identity proves all marker and clause Counters equal; changed representations still run reference scans. |
| Template variables | Regex over both complete representations | Protected fixed-field extraction once; exact unit identity protects the rest; changed text uses reference evaluation. |
| Protected anchors/entities | `count` on both full strings for every unique anchor | Original presence checked once. Exact identity proves count equality, but absent anchors still FAIL. |
| Code fences/blocks | Both full code scans plus fence-line counts on both | Original self-validity once. Equal bytes prove equal block sequence; unclosed fences still FAIL. |
| JSON structure | Two strict parses, two shape traversals | One strict parse and shape traversal for identity; duplicate keys, nonfinite constants and recursion errors still fail. Optional schema validators remain unchanged. |
| Provenance | Fact validation/identity maps plus membership on both strings | Same frozen provenance validation; exact equal text needs membership once. Unsupported model-generated promotion remains invalid. |
| Canonical JSON serialization | Multiple unit/index encodings and two complete integrity strings | Snapshot and exact delta avoid the second full integrity string. Some encodings remain necessary for independent frozen checks/binding; not hidden or zero-filled in timing. |
| Unicode normalization | None | None added. Byte/string equality is exact; no case/Unicode normalization beyond the original marker semantics. |
| Hash generation | No persistent content fingerprint | No content hash introduced. Source/evidence-file hashes concern artifact retention only. |
| Repricing | Worker revalidation plus final native-count quote/planner | Retained distinct safeguards. Pricing consumes counts/cache/latency/cost/quality metadata. No new prompt parse in quote. Parent analysis is planner/context binding, not price computation. |
| Telemetry | Durable metadata write after provider completion | Already outside dispatch path. No new queue is needed; adding one would add loss/shutdown semantics without dispatch benefit. Required security/spend/auth writes stay synchronous. Qualification conservatively adds measured post-provider telemetry time. |

## Proof and limits

The snapshot is also bound to the exact tool protocol and protection permissions.
A stale-policy reuse differential case was discovered, qualification stopped,
and this binding was added before three fresh final qualification repeats.
The preliminary discrepancy and every earlier benchmark sample are preserved.

The optimization is intentionally narrow: exact canonical identity. It does not
approximate counters, skip changed text, infer semantic equivalence, accept a
fingerprint, or trust a client-supplied delta. The worker derives its own snapshot
and delta from closed fixtures. An altered source binding or failed proof routes
to the original evaluator. Non-reflexive checks (anchor presence, valid fences,
JSON/schema and provenance validity) remain essential even on identical bytes.

Snapshot/delta content exists only within one supervised worker invocation;
snapshot fields are immutable, content fields have suppressed repr, and pickle
serialization is refused. No global or cross-request cache exists. Snapshots
never enter IPC/telemetry; only fixed quality/timing/count metadata leaves.

Both worker and external/custom callback process boundaries are unchanged.
OS watchdog/termination, queue, IPC byte limit and cancellation/reaping remain
the frozen supervisor's implementation. This work does not approve the rejected
experimental thread path. Gemini UNKNOWN still selects NO_OP in the real gateway.

Evaluation semantic comparisons exclude only observational latency and
independently generated fallback UUIDs; status, confidence, ordered failed checks,
all integrity statuses, semantic result and fallback strategy/action/reason must
match. Any disagreement stops qualification.
