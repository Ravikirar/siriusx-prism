# SiriusX Prism private beta remediation — offline pre-flight

Generated 2026-09-27T09:57:20.754697+00:00. **No new live provider traffic. No approval for requests 26–100.**

**OPTIMIZATION BETA: STILL BLOCKED BY CACHE ACCOUNTING**

**OPTIMIZATION BETA: BLOCKED BY LATENCY**

The investigation proved and reduced unnecessary beta.1 NO_OP work in a separate
0.1.0-beta.2 overlay. Combined local P95 improved 44.8% from
934.639 to 516.099 ms, but does not
meet the unchanged 500 ms ceiling. The largest cohort P95 is
536.124 ms. No real Gemini cohort has
verified cache-ineligibility evidence. Tranche 2 is **NOT READY**. beta.2 is
prepared offline and is not deployed; live=false, optimization=false,
shutdown=true remain in the authoritative retained state.

## Required outcome fields

| Field | Finding |
|---|---|
| Tranche 1 P95 measured overhead | 2,382.986 ms; historical composite, not local CPU time |
| True SiriusX local P95 overhead | beta.1 934.639 ms; beta.2 516.099 ms, mocked in-process ASGI |
| True SiriusX TTFT overhead | Live client TTFT unavailable; beta.2 local-only mock first-body P95 516.098 ms |
| Provider variance contribution | Not identifiable from retained Tranche 1 metadata; no matched DIRECT calls |
| Metric bug found | YES: scope/label and TTFT boundary; older paired harness has asymmetric probe/end boundaries |
| NO_OP unnecessary work found | Transform/evaluation subprocess, second native count, repeated analysis/serialization/duplicate scans, watcher cleanup waits |
| Performance changes required | YES; separate beta.2 fast path and stop-event watcher implemented; authentication/durable-state tails still exceed budget |
| Cache UNKNOWN count | 20 Tranche 1 attempts, including 13 completed and 7 blocked; 14 native-count candidate quotes are negative under worst-case cache accounting even at zero added latency |
| Provably CACHE_INELIGIBLE cases | 0 real configured-profile cases |
| Cache NOT_APPLICABLE cases | 0 real configured-profile cases |
| Expected provider gross saving | Actual tranche $0; conditional dedup examples $0.000832–$0.005632 at stated TEST DATA below |
| Expected execution cost | Conditional 100 ms example $0.0000033; at unchanged 500 ms ceiling $0.0000149 |
| Expected latency penalty | $0.0001 at hypothetical 100 ms; $0.0005 at 500 ms |
| Expected modelled net saving | Conditional examples -$0.0012713 to $0.0035287, including $0.002 native-count reservations; no accepted real dedup request |
| RC1 changed | **NO** |
| beta.2 required | **YES**, implemented as a separate source overlay, not activated |

## Timing reconstruction and measurement correction

[Per-request reconstruction](siriusx-beta-remediation/tranche1-timing-reconstruction.json)
covers all 13 successful requests. Historical total is gateway entry through
provider-result validation. Historical added is that total minus the **same
request's generation-adapter window**. Ordinary generation latency is already
subtracted; this is not subtraction of an unrelated DIRECT sample. The derived
generation window includes provider waiting, parser/closing work and scheduling,
so it is not a pure network measurement.

The added figure retains two native countTokens network waits and excludes the
subsequent journal fsync and client serialization/delivery. Worker transform
wall time exists but is an aggregate, not individual analysis/evaluator stages.
Arrival before gateway entry, auth, parsing, native-count waits, cache decision,
planner, economics, prechecks, dispatch, provider headers, first network byte,
postprocessing, telemetry and client completion were not separately timestamped.
Those fields remain null; retrospective local pre/post or provider variance
numbers would be invented. No historical timings or usage counts were changed.

Both earlier DIRECT and SIRIUSX calibration timers were monotonic. Their end
includes checks and settlement/fsync, and SIRIUSX additionally performs a probe
GET inside its measured window. Sequential generations are different provider
samples. Those paired differences cannot identify gateway processing. Persistent
HTTP clients are used, so a fresh client per request is not the observed cause;
retained data cannot separate DNS/TLS or connection reuse from provider waits.
The dashboard is not on the request path. Native upstream TTFT records first
visible text, while beta streaming buffers the bounded complete output until
quality passes. Client TTFT and upstream TTFT have different semantics.

The external measurement harness now uses monotonic arrival, pre-dispatch,
generation completion, first client body and final body boundaries with
metadata-only exclusive/inclusive spans. Total local is arrival to final body
minus the provider stub's measured work. The provider has no sockets, HTTP
client, API key or network latency. Durable auth, policy/route rechecks,
admission, native-count reservation, generation reservation, output validation,
telemetry fsync and response serialization are included. This fixes the local
measurement methodology without redefining historical economics.

| beta.2 boundary | Median ms | P90 ms | P95 ms | P99 ms |
|---|---:|---:|---:|---:|
| SIRIUSX_PRE_PROVIDER_OVERHEAD | 401.474 | 487.313 | 511.744 | 558.477 |
| SIRIUSX_POST_PROVIDER_OVERHEAD | 3.836 | 4.605 | 4.866 | 5.992 |
| TOTAL_GATEWAY_LOCAL_OVERHEAD | 405.290 | 489.987 | 516.099 | 563.262 |
| LOCAL_CLIENT_FIRST_BODY | 405.289 | 489.973 | 516.098 | 563.241 |

PROVIDER_UPSTREAM_NETWORK_LATENCY is **0 ms in this mock benchmark** and
**unresolved in the historical stage split**. Percentiles of stages cannot be
added to obtain the total percentile. Mock TTFT is not a live TTFT prediction:
buffered streaming can add remaining upstream completion time before first
client text. Additional native-count waits also remain operational overhead.

## Authoritative local benchmark

100 small, 100 medium and 100 large NO_OP requests **per version**, alternating
stream/nonstream. All 600 succeeded as NO_OP, quality PASS, zero raw fallbacks.
First cold samples were included. This is a single-instance Windows benchmark;
no TCP front end, DNS/TLS or provider network. The large 800-unit CPU shape uses
64,000 **mock** native tokens; actual Tranche 1 large shapes exceeded the 65,000
admission limit. These measurements are not proof those real large requests are
admissible. Isolated mock spend epochs and rate history were reset outside the
timer to avoid real expenditure/rate waiting; production caps were not changed.
The beta.2 batch overlapped the first targeted mock test run for part of its
small cohort. Both versions used the same host and fixture shapes, but scheduling
and background-load conditions were not controlled. The retained beta.2 P95
is reported as measured, including tails; no samples were trimmed or rerun to
claim a pass. Authentication is included, not subtracted as a fixed offset.

### beta.1 before remediation

| Cohort (100 each) | Stage | Median ms | P90 ms | P95 ms | P99 ms |
|---|---|---:|---:|---:|---:|
| SMALL | Authentication | 318.690 | 385.790 | 394.994 | 406.048 |
| SMALL | Analysis | 5.622 | 9.022 | 12.173 | 15.201 |
| SMALL | Planner | 3.235 | 5.214 | 6.704 | 9.843 |
| SMALL | Telemetry | 1.624 | 2.595 | 2.823 | 3.218 |
| SMALL | Total local | 625.479 | 700.349 | 723.753 | 829.466 |
| MEDIUM | Authentication | 326.542 | 385.421 | 406.880 | 427.502 |
| MEDIUM | Analysis | 14.352 | 27.437 | 29.962 | 36.219 |
| MEDIUM | Planner | 2.969 | 6.077 | 6.450 | 7.274 |
| MEDIUM | Telemetry | 1.777 | 2.512 | 2.628 | 2.764 |
| MEDIUM | Total local | 680.431 | 760.573 | 811.524 | 856.040 |
| LARGE | Authentication | 312.188 | 375.205 | 398.865 | 524.434 |
| LARGE | Analysis | 38.681 | 60.153 | 62.848 | 72.067 |
| LARGE | Planner | 3.574 | 7.188 | 9.004 | 10.577 |
| LARGE | Telemetry | 1.815 | 2.439 | 2.535 | 2.837 |
| LARGE | Total local | 828.948 | 957.679 | 998.897 | 1101.443 |

### beta.2 after remediation

| Cohort (100 each) | Stage | Median ms | P90 ms | P95 ms | P99 ms |
|---|---|---:|---:|---:|---:|
| SMALL | Authentication | 326.633 | 422.617 | 465.141 | 486.416 |
| SMALL | Analysis | 1.881 | 2.502 | 3.080 | 3.439 |
| SMALL | Planner | 2.710 | 3.981 | 4.931 | 5.379 |
| SMALL | Telemetry | 2.211 | 2.764 | 2.912 | 3.210 |
| SMALL | Total local | 376.993 | 472.717 | 496.557 | 548.046 |
| MEDIUM | Authentication | 351.877 | 415.966 | 427.218 | 471.744 |
| MEDIUM | Analysis | 4.285 | 5.411 | 5.691 | 6.948 |
| MEDIUM | Planner | 2.899 | 3.874 | 4.469 | 4.859 |
| MEDIUM | Telemetry | 2.278 | 2.662 | 2.898 | 3.082 |
| MEDIUM | Total local | 407.393 | 479.090 | 489.987 | 542.741 |
| LARGE | Authentication | 359.808 | 446.063 | 474.452 | 505.663 |
| LARGE | Analysis | 9.473 | 10.957 | 11.573 | 16.303 |
| LARGE | Planner | 3.178 | 3.922 | 4.339 | 5.275 |
| LARGE | Telemetry | 2.328 | 2.928 | 3.134 | 3.892 |
| LARGE | Total local | 422.610 | 511.382 | 536.124 | 570.890 |

Raw [beta.1 samples](siriusx-beta-remediation/offline-latency-samples.json) and
[beta.2 samples](siriusx-beta-remediation/offline-latency-samples-beta2.json)
retain stage durations and call counts only. Analysis includes instrumented
analysis/structure/tokenization work; beta.1 performs repeated worker scans,
while beta.2 runs the required analyzer once. Module timing instrumentation
itself is included. The benchmark is authoritative for this local setup, not
a production latency guarantee.

## Proven performance defect and beta.2 changes

[Pre-change proof](siriusx-beta-remediation/PROVEN_PERFORMANCE_ISSUES.md) was
recorded before implementation. beta.1 worker P95 was
324.612 ms, with four structure scans and
304/1,072/2,608 heuristic token-counter calls per small/medium/large request.
Its UNKNOWN-cache parent gate already excluded deduplication. Starting a
transform/evaluator worker and counting the candidate again was unnecessary.
The transform output could not authorize economic selection.

A synchronous-completion coroutine under Starlette disconnect probing
reproduced 58–71 ms cleanup waits. The old watcher could consume cancellation
inside its probe and then sleep a further 50 ms. beta.2 waits on the existing
stop event with the same 50 ms deadline, so cleanup wakes immediately and
disconnect cancellation remains effective. Post-provider P95 dropped from
66.432 to
4.866 ms.

The separate [beta.2 overlay](siriusx-beta2/README.md) keeps the frozen ephemeral
analyzer and pure planner. Under UNKNOWN it submits no transformation candidate
and requires NO_OP (RAW_FORWARD for an explicit allowed user bypass) before dispatch.
It preserves the original exact system,
tool history, tool definitions and JSON schema. It performs one necessary
original count, all existing privacy/route/auth rechecks and durable spend
controls, original generation, and exact synthetic-output/accounting validation.
It does not invoke the worker, candidate count or extra duplicate scans. No
deduplication, semantic compression, model routing or automatic retry is enabled.
Local/model errors stop; an exception never grants permission to send anything.
Frozen fallback/controller code is untouched. This is not a general raw-content
gateway or a new optimization policy.

The remaining dominant stage is scrypt authentication: beta.2 auth P95
462.848 ms and P99
503.835 ms. Its strength remains N=16384/r=8/p=1.
Durable SQLite commits/admission and policy checks add tens of milliseconds.
Telemetry P95 is 3.004 ms; pricing/planner is
a few ms. Telemetry is still synchronous and durable; no dashboard calls or
new HTTP client are introduced. There is insufficient evidence to blame
ordinary provider generation for this local >500 ms tail, or to weaken auth,
relax durability, cache allow decisions, or raise the latency floor. Further
capacity/auth implementation investigation is needed before a reliable pass.

## Cache evidence and the offline deduplication cohort

UNKNOWN → DEDUPLICATION INELIGIBLE remains unchanged. The exact-model official
[Gemini model documentation](https://ai.google.dev/gemini-api/docs/models/gemini-3.1-flash-lite)
supports caching; the reviewed
[cache documentation](https://ai.google.dev/gemini-api/docs/generate-content/caching)
does not establish an exact Developer API cache minimum for this profile.
No reviewed request-level control proved implicit cache disabled. A nonce,
store=false, absent cached usage, another model's threshold or a generic
Firebase-family threshold cannot supply that proof. The 1,048,576 worker cache
minimum is unverified capability data (it matches context-window size); it was
not used to authorize optimization and is not promoted to evidence.
[Detailed evidence](siriusx-beta-remediation/CACHE_EVIDENCE.md) is retained.

The offline demonstrator requires verified capability evidence matching exact
provider/model/service. A documented no-cache provider or verified per-request
disable can establish NOT_APPLICABLE; exact native counts below a documented
matching minimum can establish CACHE_INELIGIBLE. Those examples are **TEST DATA**,
not a Gemini cohort and not wired into the live gateway. Zero real qualifying
cases were found. All 20 existing requests remain UNKNOWN; no fields are
silently converted to zero and no stable prefix is rewritten.

Four offline public synthetic cohorts contain 800 context units with exact
source/content copies and explicit set semantics. Frozen DeduplicateStrategy
and integrity/controller checks pass at 10/20/30/40%: 80/160/240/320 units removed.
All retain messages, entities, numbers, negations, code promise, tools/history,
schema, protected anchors, provenance and the exact static prefix. This proves
deterministic transformation safety for these fixtures, not economic eligibility.

| Duplicate density | Exact removed units / 800 | Conditional net at 100 ms | Net % | Conditional eligibility | Real Gemini |
|---|---:|---:|---:|---|---|
| 10% | 80 | $-0.0012713 | -7.946% | TOO_FEW_DUPLICATES, SAVING_BELOW_THRESHOLD | UNKNOWN → NO_OP |
| 20% | 160 | $0.0003287 | 2.054% | SAVING_BELOW_THRESHOLD | UNKNOWN → NO_OP |
| 30% | 240 | $0.0019287 | 12.054% | PASS if all stated evidence/gates hold | UNKNOWN → NO_OP |
| 40% | 320 | $0.0035287 | 22.054% | PASS if all stated evidence/gates hold | UNKNOWN → NO_OP |

The request to make 10% eligible conflicts with the retained 15% floor; the
floor wins. 20% also cannot be called eligible if the net floor fails. The
30/40% results above are hypothetical native-count TEST DATA (64,000 input
tokens, proportional reductions) at 100 ms with proven no-cache evidence and
all other gates assumed valid. They do not use heuristic counts as native proof,
do not assert any real Gemini eligibility and do not enable execution in beta.2.
Actual transformations and mocked repricing are separate evidence dimensions.
No future live reprice is authorized. The current full-local latency gate fails.

## Economic accounting

Tranche 1 NO_OP sent 210,222 tokens unchanged and earned $0 gross provider
savings. Its completed-request modelled net -$0.048420993 is:
-$0.0006519 execution -$0.026 native-count reservations -$0.021769093 latency
penalty. Seven blocked requests retained another $0.008 count reservations;
their local cost is unmeasured. These are gateway operating costs, not a
deduplication experiment. Negative NO_OP net does not prove deduplication
uneconomic. No observed invoice charge or dollar saving is inferred.

Conditional dedup repricing below keeps the configured $0.25/M input and $1.50/M
output snapshots, not authoritative internet prices. It credits no avoided
output dollars and reserves the full 512-token output upper bound ($0.000768)
on the transformed side. Baseline lower is the uncached input charge only.
There is no double-counted cache-loss debit. Two $0.001 diagnostic count
reservations remain an operating cost even when generation savings are positive.

| Duplicate density | Avoided input charge | Conservative provider gross | Execution | Count reservations | Latency penalty | Modelled net |
|---|---:|---:|---:|---:|---:|---:|
| 10% | $0.0016 | $0.000832 | $0.0000033 | $0.002 | $0.0001 | $-0.0012713 |
| 20% | $0.0032 | $0.002432 | $0.0000033 | $0.002 | $0.0001 | $0.0003287 |
| 30% | $0.0048 | $0.004032 | $0.0000033 | $0.002 | $0.0001 | $0.0019287 |
| 40% | $0.0064 | $0.005632 | $0.0000033 | $0.002 | $0.0001 | $0.0035287 |

At the unchanged 500 ms limit, execution is $0.0000149, penalty $0.0005 and
30/40% conditional net becomes $0.0015171/$0.0031171. These are scenarios, not
measurements of a dedup gateway. At 501 ms the strategy is rejected regardless
of positive dollars; UNKNOWN or non-PASS quality rejects it independently.

The earlier [nine-pair native Gemini study](staging-gemini-dedup-rc1/ECONOMIC_PROOF_REPORT.md)
remains a conditional reference, not cache or invoice proof. Its best LARGE_40
68,249→41,049 example has $0.0068 uncached usage gross and $0.00000910 modelled
warm marginal execution, but **exceeds today's 65,000 original-token cap**.
MEDIUM_40 27,125→16,373 has $0.002688 avoided input charge; under the current
conservative output bound, $0.002 counts and 100 ms penalty it has
-$0.00018330 conditional net. The historical proof omitted these current beta
operational costs. Neither result justifies changing cache/spend/latency policy.

## Verification, retention and next gate

1632 tests passed in the full Python batch (1,476 frozen core, 95 unchanged
beta.1, 61 initial beta.2). The final beta.2 batch passed 62 tests,
including one added full strategy-integrity test and the explicit frozen-planner
bypass decision binding. The normal benchmark path is unchanged by that binding.
Together that is
1633 distinct Python tests plus 21 frontend tests:
**1654 passed, 0 failed, 0 skipped**. Ruff undefined/unused
checks pass. One existing Starlette/httpx TestClient deprecation warning remains;
no frozen dependency or code was changed to suppress it. 600 mock measurements
and 435 independent retention checks also pass. See
[test summary](siriusx-beta-remediation/test-summary.json) and retained JUnit XML.

Frozen source and release identity hashes (99 each), the 202-file beta.1 frozen
copy, prior beta application, approved config and parent ledger pin are
unchanged. beta.2 config source is byte-identical; all approved thresholds,
prices and caps are retained. beta.2 defaults to the existing beta.1 state path,
reuses spend.sqlite3/auth/control flags and has a separate metadata journal.
No new default ledger resets the previous reservations.

Retained lifetime reservations are **$0.30568923**, with 192 provider operations
including history and 47 in beta. Zero new live calls or reservations occurred.
Hourly/day/total caps remain $0.10/$0.25/$1.00; per-request remains $0.02. Host
check finds zero beta listeners and zero beta runners/workers. Shutdown and
revocation remain effective. No key was read, prompted for or used. Only public
synthetic source fixtures and metadata-derived evidence are included.

Inception remains separately: **Functional staging: PASSED; Economic calibration:
BLOCKED BY PROVIDER ACCOUNTING**. Its usage is not normalized or used as a Gemini
offset. This report does not make production or marketing claims.

The safe conclusion is **STOP**. There is no tranche 2 approval, no optimization
enablement and no further live traffic. Remaining blockers are exact-profile
cache evidence and reliable local latency ≤500 ms. Neither is bypassed to obtain
a passing label.
