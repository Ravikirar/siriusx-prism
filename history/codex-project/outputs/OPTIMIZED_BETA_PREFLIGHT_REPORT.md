# Optimized private beta — offline pre-flight

**Current checkpoint (fast count-only qualification): PASSED — six distinct workloads ready for a separately approved live beta.** The earlier BLOCKED pre-flight text below records the state before these native counts; the final section contains the new results. Optimization remains disabled and no generation calls were made.

LIVE OPTIMIZATION PROOF: PASSED

The two independent, completed A/B DIRECT–SiriusX pairs passed exact native input accounting, request-body/model binding, streaming, output quality, integrity, privacy and tool checks. Each removed >2,000 provider input tokens, retained CACHE_INELIGIBLE, had positive gross and modeled net value, and spent <500 ms in local optimization. This is a proof of those two workloads only.

The original three-pair mini-tranche remains **stopped**, because Pair C DIRECT returned HTTP 503 (PROVIDER_TRANSIENT_503). C optimized was never sent. Its evidence and dollar hold remain in the unchanged run journal. The first DIRECT 503 is also preserved. Neither failed attempt enters matched-pair savings. No provider call or retry occurred in this pre-flight.

| Completed pair | Direct → optimized input | Removed | Direct provider cost | Optimized provider cost | Input gross saving | SiriusX execution | Modeled net | Optimization ms | Request TTFT Δ ms | Total latency Δ ms | Quality/integrity |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| A | 3235 → 988 | 2247 (69.45904173106646058732612056%) | $0.00256125 | $0.00087600 | $0.00168525 | $0.0000062 | $0.00156326540008857846 | 115.78 | 4005.82 | 4007.99 | PASS/PASS |
| B | 3235 → 1095 | 2140 (66.15146831530139103554868624%) | $0.00261000 | $0.00100500 | $0.00160500 | $0.0000062 | $0.00142420299999527633 | 174.60 | -759.80 | -760.39 | PASS/PASS |

Across **2 completed pairs**: verified provider **input** saving $0.00329025 (67.80525502318392581143740340% of baseline input cost); modeled net $0.00298746840008385479 (34.36834512607253137762438884% of the unchanged policy baseline with equal output allowance). The direct/optimized provider-cost cells include observed output cost. The unchanged modeled net retains execution cost and latency penalty. These are configured-rate estimates, not invoice reconciliation or a general average.

Median native token reduction: 2193.5 tokens (67.81%). Median/P95 local optimization latency: 145.19/171.66 ms (descriptive only, n=2). Quality failure rate: 0/2 evaluated optimized pairs. Provider failure rate: 2/6 generation attempts (both DIRECT HTTP 503, including original attempt). No inference about future provider availability follows from six attempts.

CACHE ECONOMICS: UNVERIFIED. No cache saving is included or claimed.

## Proposed tranche controls

This is **pre-flight only**. Twenty-five distinct public synthetic payloads were generated and passed offline deterministic transformation/integrity checks. They cover actual exact-duplicate unit densities 18/28 (~64.29%), 20/28 (~71.43%), and 21/28 (75%), plus plain text, Hindi/Unicode, numbers, negation, structured JSON output and retained tool protocol. The prior nominal 65% qualified fixture actually used a 75% construction; this new true ~65% group has no provider proof of >=2,000 removable tokens. No native token count, cache state or positive economics is inferred for any changed body.

Every new candidate requires countTokens receipts for the exact original and transformed native body/model and a fresh count before optimized dispatch. The unchanged gate must establish original <=3,300 and <4,096, no explicit cache reference, CACHE_INELIGIBLE, >=2,000 removable provider tokens, privacy/route PASS, integrity/quality PASS, READY worker, positive gross and net value, and full pre-provider optimization <=500 ms. A candidate failing any gate is excluded/NO_OP; UNKNOWN cache stays NO_OP. Offline integrity does not qualify a live request.

For this proposed beta, an independent DIRECT 429/5xx marks that pair PROVIDER_UNAVAILABLE, retains its evidence and full conservative reservation, and forbids its optimized counterpart. The next independent pair may proceed only while the provider circuit breaker remains closed. The breaker opens for **3 consecutive 429/5xx** or **at least 4 failures in the last 10 provider operations** (native counts and generations); it remains open for the tranche. Other HTTP failures and hard safety/economic gates stop the tranche. No automatic retries. Incomplete or unavailable pairs are excluded from savings; prior completed pairs remain counted.

Proposed maximum: **25 independent matched workloads**, **50 generation attempts** and, if all complete, up to 100 exact count operations. New tranche sub-cap **$0.22**: 50 worst-case $0.004395 generation reservations = $0.21975. This is below the unchanged $0.25 daily ceiling and leaves $0.00025 sub-cap margin. The unchanged $0.10 hourly, $0.02 per-request, $1 lifetime, rate/admission and privacy controls also remain authoritative. Reserve before every dispatch in the retained shared ledger; zero-dollar count operations still consume admissions. The dry-run control module cannot reserve or dispatch. Current conservative lifetime hold is $0.37399798/$1, including both failed 503 holds. No new spend was reserved here.

New exact Gemini receipts and a separately approved, operator-started runner are still needed before this varied cohort can be called READY. The existing two unique historical bodies are not substituted for 25 independent workloads. No live optimized request is approved by this report.

Optimized beta pre-flight: BLOCKED
Qualified workloads: 0/25 new; 2 historical distinct bodies (A/B) already used for live proof
Provider-failure policy: no retries; 3 consecutive 429/5xx or >=4/10 provider operations opens breaker
Tranche request cap: 25 matched workloads; 50 generation attempts; up to 100 count operations
Tranche spend cap: $0.22, under the unchanged $1 lifetime cap
Targeted tests: 84 offline tests; 260 frozen preservation checks
Passed: 84
Failed: 0
RC1 changed: NO

## Fast count-only qualification

Candidates checked: 9
Qualified: 6
Rejected: 3

| Candidate | Original | Transformed | Removed | Reduction | Gross USD | Modeled net USD | Quality |
|---|---:|---:|---:|---:|---:|---:|---|
| SYN-02 | 3247 | 1107 | 2140 | 65.90699106867878041268863566% | 0.00160500 | 0.00121670 | PASS |
| SYN-03 | 3252 | 1005 | 2247 | 69.09594095940959409594095941% | 0.00168525 | 0.00129695 | PASS |
| SYN-05 | 3248 | 1108 | 2140 | 65.88669950738916256157635468% | 0.00160500 | 0.00121670 | PASS |
| SYN-06 | 3244 | 997 | 2247 | 69.26633785450061652281134402% | 0.00168525 | 0.00129695 | PASS |
| SYN-08 | 3252 | 1112 | 2140 | 65.80565805658056580565805658% | 0.00160500 | 0.00121670 | PASS |
| SYN-09 | 3246 | 999 | 2247 | 69.22365988909426987060998152% | 0.00168525 | 0.00129695 | PASS |

Count operations: 18
Provider failures: 0
Targeted tests: 7
Passed: 7
Failed: 0
RC1 changed: NO

Stage: PASSED; reason: NONE.
No generation calls, automatic retries, deployment, or safety-policy changes occurred.

FAST QUALIFICATION: PASSED
6 OPTIMIZED BETA WORKLOADS READY
