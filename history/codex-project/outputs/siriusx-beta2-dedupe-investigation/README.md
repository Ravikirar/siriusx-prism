# Offline dedupe investigation

This directory is evidence and a rejected/experimental execution candidate,
not an installed Beta.2 module, gateway feature, deployment or release.
Frozen RC1, Beta.1, the existing Beta.2 operational overlay and cache classifier
are unchanged. Real Gemini cache UNKNOWN still selects NO_OP. No live provider
client, key input, provider URL or retry option exists in this runner.

`benchmark.py` exercises real ASGI admission, scrypt authentication, durable
spend controls, frozen analyzer/planner, registered DEDUPLICATE, integrity
evaluation, native-shaped recount, economics and metadata journaling. Provider
IO is a sealed socket-free mock. All usage and cost figures are TEST DATA.
The ONLY mock token counter is ceil(forwarded UTF-8 bytes / 5); it is never used
as an offset, normalization or reinterpretation of Gemini usage.

Old isolation uses the unchanged supervisor and old worker algorithm/context.
The new candidate removes process startup/IPC and replaces quadratic permission
enumeration with exact permissions supplied by the same generated fixture.
All frozen execution, evaluation, fallback and economics functions remain.
The job interface has only fixed cohort/layout IDs and a validated 32-character
non-secret nonce. It cannot accept requests, callback objects, code, modules,
tokenizers, evaluators, URLs or arbitrary executable configuration.

Input domain: 320, 800, 1200 and 1228 fictional documents; each document is
shorter than 512 characters. MAXIMUM is padded to exactly 325000 native MOCK
bytes/65000 MOCK tokens. Public beta admission remains the original nine cases
and 2048-byte public envelope. VERY_LARGE and MAXIMUM are offline-only fixtures.

The owned thread has one admission and no pending queue. Cancellation requests
stop at the next stage boundary and drains the task before releasing admission.
Python threads do not provide process-style hard preemption. A 500 ms timeout
never authorizes optimized forwarding; deadline failures become raw fallback
only after allowed-route checks. External/custom callbacks remain supervised
or are rejected by RC1's unchanged registration/dispatch.

Coarse probes use a few clock pairs per whole function, never recursive clone
spans, profilers, tracing or text-bearing measurements. All instrumentation time
is included. Timers marked inclusive must not be summed together. Percentiles
are nearest-rank; cold samples are included; all failures are retained. Mock
ledgers are reset outside the timer only to repeat bounded trials without rate
waiting, and are separate from the retained authoritative live ledger.

The complete pre-provider timer includes the generation reservation and last
routing/revocation checks. Telemetry normally occurs after provider completion;
its separately measured durable write is added to the pre-provider time for the
conservative qualification gate. No mock response bytes or raw fixture text are
saved. `quality_breakdown.py` and tracemalloc stress runs are separate diagnostics,
not qualifying timing runs.

Use the final report and `final*-samples.json` for conclusions. `smoke`,
`diagnostic` and `run*` are preserved preliminary observations; their early
optimization-ready timer omitted the final generation-dispatch preflight and
is not the final complete-path qualifier. The interrupted `qualify1` journal
is not a completed run. The three `final*` runs checkpoint metadata and include
complete dispatch timing. A scoped Windows power request prevents automatic
system sleep during each benchmark, and is released at exit.

Run offline with the already bundled dependency paths in PYTHONPATH:

```powershell
$env:PYTHONPATH='work/beta2-crypto-deps;outputs/siriusx-beta2-dedupe-investigation;outputs/siriusx-beta2-remediation;outputs/siriusx-beta2;outputs/siriusx-beta;outputs/siriusx'
& work/rc1-final-wheel/Scripts/python.exe outputs/siriusx-beta2-dedupe-investigation/benchmark.py --samples 100 --run 1 --label myrun1 --detailed
& work/rc1-final-wheel/Scripts/python.exe outputs/siriusx-beta2-dedupe-investigation/stress.py
```

Windows supervised process tests require the host Job Object permission.
Do not run stress/tests concurrently with qualifying latency measurements.
