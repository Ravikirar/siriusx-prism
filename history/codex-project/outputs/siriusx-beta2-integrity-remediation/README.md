# Offline Beta.2 integrity remediation

Latest FAST BETA checkpoint: read `fast-status.json` and the current
`outputs/PRIVATE_BETA_REMEDIATION_REPORT.md`. The minimal `fast_launch.py` entry
statically preloads only the owned internal worker before READY. One representative
300-request run passed 500 ms; the full suite ran once afterward. Earlier
guarded/preliminary runs below remain historical and preserved. `write_report.py`
rebuilds that earlier report; `write_fast_report.py` produces the latest fast cycle.
Gemini UNKNOWN => NO_OP and all process isolation remain unchanged.

Separate candidate and evidence only. No frozen RC1 file or operational Beta.2
gateway is edited. No deployment, live provider request, optimization enablement,
Tranche 2 approval, policy increase or Gemini cache-rule change.

Read BASELINE.md before AUDIT.md. Original final benchmark files remain untouched
and pinned in baseline.json. The prior active remediation report is preserved as
BASELINE_PRIVATE_BETA_REMEDIATION_REPORT.md before the requested report update.

The immutable request-local IntegritySnapshot and TransformDelta prove exact
normalized identity. Equal bytes prove equal number/date/negation/constraint/
variable counters. Original self-validity (anchors, code fences, strict JSON,
schema, provenance) is still necessary. Unsupported/changed inputs use the frozen
reference evaluator. No regex grammar, Unicode normalization, semantic confidence
or quality threshold is changed. The proof is never supplied by a client.

The new worker runs through the unchanged supervised process implementation;
OS termination/reaping, bounded queue and IPC limits remain intact. Custom/external
callbacks still use frozen supervised dispatch. The rejected thread candidate
from the prior investigation is not adopted.

All provider IO in benchmarks is the same sealed socket-free mock. Counts/prices
are TEST DATA, not Gemini usage or billing. Native-shaped transformed counting
remains once per trial and is reused; frozen heuristic counts stay explicitly
estimated and cannot replace provider framing. Telemetry already occurs after
dispatch, so no new lossy queue or asynchronous journal is introduced.

Qualification includes authentication, durable policy/spend checks, all worker
work (including snapshot construction), recount, repricing and final guarded
dispatch. Durable post-provider telemetry is measured separately and added
conservatively. Cold/failed/slow samples remain included; P95 is nearest rank;
median is the ordinary median. The gate uses the worst cohort P95 of each run,
never an average. Do not run tests/diagnostics concurrently with qualification.

```powershell
$env:PYTHONPATH='work/beta2-crypto-deps;outputs/siriusx-beta2-integrity-remediation;outputs/siriusx-beta2-dedupe-investigation;outputs/siriusx-beta2-remediation;outputs/siriusx-beta2;outputs/siriusx-beta'
$env:PYTHONDONTWRITEBYTECODE='1'
& work/rc1-final-wheel/Scripts/python.exe outputs/siriusx-beta2-integrity-remediation/benchmark.py --samples 100 --run 1 --label another1
```

Use distinct labels for repeats 2 and 3. Never overwrite retained final samples.
The final corrected-version repeats are guarded1/guarded2/guarded3. The earlier
final1/final2/final3 runs are preserved preliminary observations from before
the stale-tool-policy binding correction; they are also reported, never trimmed.
Windows Job Object checks need host execution permission. Benchmark sleep
prevention is scoped to the process and released at exit, with no persistent
power/display setting changes. Disposable mock ledgers live under work/;
authoritative historical/provider ledgers are never reset.

Use the current report at outputs/PRIVATE_BETA_REMEDIATION_REPORT.md and this
directory's status/evidence/retention verification for the latest conclusions.
Earlier reports and their pinned release identities remain historical.
