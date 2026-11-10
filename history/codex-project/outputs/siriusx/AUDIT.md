# SiriusX RC1 — forensic runtime security closure

**SIRIUSX CONTEXT OPTIMIZER 0.1.0-rc.1**

**SECURITY CLOSURE: PASSED**

**RELEASE CANDIDATE GATE: PASSED**

Date: 2026-09-26T15:51:31.691896+00:00. This section supersedes the historical blocked RC1 assessment below. No deployment or publication occurred. Exact local image configuration digest: `sha256:08ec96dae5e18e03722d23f4df570f79f4055f3d3f701bafb38802700fb2a0fe`; no published registry digest is claimed.

P0: 0 observed. P1: 0 for the reviewed shipped runtime. Privacy blockers: 0. Correctness blockers: 0. Critical exploitable runtime findings: 0. High exploitable runtime findings: 0. Every original high/critical finding has a disposition; the full 60-row table and 13 requested forensic fields are in `dist/DEPENDENCY_SECURITY_ASSESSMENT.md` / `VULNERABILITY_TRIAGE.json`.

| Severity | Before | Fixed via physical package removal | Not applicable to shipped runtime | Unresolved | Raw final scan |
| --- | ---: | ---: | ---: | ---: | ---: |
| CRITICAL | 5 | 3 | 2 | 0 | 2 |
| HIGH | 55 | 45 | 10 | 0 | 10 |

Removed 72 OS packages. Retained 33 real package payloads, original CPython 3.12.14, all 1,809 Python/application files, and byte-identical required native libraries. All 61 application source files match the original RC1 wheel. Frozen planner/privacy/quality/economic/fallback behavior is unchanged. The official bookworm base is still the latest same-family digest, with no newer fixed bookworm package candidates. No dependency version upgrade, Alpine/musl switch, scanner ignore or suppressed finding was used. The final single layer contains the same minimized Debian filesystem without deleted bytes in ancestor layers.

Nine retained rows are source/binary false positives; three retained SQLite rows are `NOT_RUNTIME_REACHABLE` under the frozen code. SQLite/FTS5 remains installed and vulnerable if a new integration exposes it; it was not falsely declared patched or disabled. Source/control-flow review, exact code hashes, parent audit hooks and all live warm-worker maps establish the shipped request boundary. Seven synthetic live probes included SQL and module-field inputs without SQLite loading or secret leakage. Custom SQL/plugins, dependency/base changes, writable mounts or elevated privileges require a new review. No exploitable residual exception was accepted. Lower-severity scan rows remain for later triage.

## Final regressions after image changes

| Scope | Total | Passed | Failed |
| --- | ---: | ---: | ---: |
| Full current Linux source suite, including new adversarial gate cases | 1,476 | 1,476 | 0 |
| New Windows adversarial applicability gate cases | 14 | 14 | 0 |
| Instrumented final-image packaged artifact suite | 24 | 24 | 0 |
| Final-image artifact suite, 512 MiB / 1 CPU | 24 | 24 | 0 |
| Final-image artifact suite, 256 MiB / 0.5 CPU | 24 | 24 | 0 |
| Final-image orchestration, signals, OOM, real mock provider, 20 cycles | 8 | 8 | 0 |
| **Security-phase final test executions** | **1,570** | **1,570** | **0** |

The prior 3,060 executions remain historical evidence; no changed application/interpreter/dependency bytes required repeating the prior Windows full suite/dashboard. Twenty lifecycle iterations and seven forensic requests are not counted again as unit tests. Intermediate layered-candidate diagnostics included one test-harness blank-line parsing error in the replacement cgroup reader; the final reader preserves all assertions and all final-image tests passed. No real provider/API key or paid API was used.

Production ready: 4157.32 ms. Twenty-cycle ready median 4647.93 ms, range 4195.27–5852.79. Shutdown median 920.94 ms, max 1220.62. Active SIGTERM cleanup 3395.79 ms; SIGINT 3346.23 ms. All owned processes/ports were reaped/released. Forced 64 MiB exhaustion observed 1 cgroup OOM-kill event and privacy STOP. No deadlines, privacy gates or fallback assertions were relaxed.

Image content inspection: 3566 files, no forbidden artifacts/test secret markers/developer paths, no application/dependency bytecode; all 156 original interpreter bytecode files retained. Image size 27776332 bytes (original 50702535). Wheel/dashboard unchanged; source archive updated only for packaging/docs/gate policy and repeat-normalized identically. Manifest records both original application build source identity and updated packaging source identity. SBOM: 16 Python dependencies, 2 application components, 33 OS packages, 51 total.

Repeatable gate validates exact application/native files, versions, absence facts, image/scan identity and reviewed launcher; new/changed findings or unclassified dispositions block. Fourteen adversarial cases pass on Windows and in the Linux full suite. CI retains raw findings and invokes that validator; remote CI remains unexecuted. Ruff scripts E9,F and tests E9 pass; unchanged application files retain prior configured mypy evidence.

Non-blocking P2/P3 observations from the prior audit remain: broader typing gaps, clean-image byte reproducibility, conservative default candidate/mock dashboard integration, remote CI not run, existing Python/TestClient warnings and owner-supplied security-contact placeholder. This is a scoped local RC gate result, not a general production-readiness claim or deployment approval.

Current full evidence: `dist/DEPENDENCY_SECURITY_ASSESSMENT.md`, `dist/RELEASE_MANIFEST.json`, `dist/SECURITY_GATE.json`, `dist/RUNTIME_SECURITY_GATE.json`, `dist/SBOM.cdx.json` and the associated hashed sidecars.

---

# Historical audit snapshots — superseded by security closure above

# RELEASE CANDIDATE RC1 — 0.1.0-rc.1

Date: 2026-09-26. **RELEASE CANDIDATE GATE: BLOCKED. Do not deploy.**

Functional verification passed. One P1 release-admission blocker remains: the pinned container OS has high/critical scanner findings without complete security closure. This is an unresolved admission gate, not a claim that 60 remotely exploitable gateway defects were reproduced. The raw findings and preliminary applicability evidence are preserved in `dist/DEPENDENCY_SECURITY_ASSESSMENT.md` and `dist/IMAGE_DEPENDENCY_AUDIT.json`. No dependency was automatically upgraded or finding suppressed. No publication, push or production deployment occurred.

P0: **0 observed**. P1: **1 unresolved security admission blocker**. P2: **4 non-blocking observations**, listed below. P3: **3 cleanup observations**, listed below. Privacy blockers: **0 observed**. Correctness blockers: **0 observed in final verification**. Prior audit sections below are historical snapshots and do not override this RC status.

## Final test evidence

| Scope | Runtime | Total | Passed | Failed |
| --- | --- | ---: | ---: | ---: |
| Windows source tree | Python 3.12.14 | 1,462 | 1,462 | 0 |
| Linux source tree | Ubuntu 26.04.1 / Python 3.14.4 | 1,462 | 1,462 | 0 |
| Windows dashboard | Node 24.19.0 | 16 | 16 | 0 |
| Linux dashboard | Node 22.22.1 | 16 | 16 | 0 |
| Fresh Windows wheel environment | Python 3.12.14, site-packages only | 24 | 24 | 0 |
| Fresh Linux wheel environment | Python 3.14.4, site-packages only | 24 | 24 | 0 |
| Actual final image artifact checks | Python 3.12.14, non-root, 512 MiB / 1 CPU | 24 | 24 | 0 |
| Actual final image artifact checks | Python 3.12.14, non-root, 256 MiB / 0.5 CPU | 24 | 24 | 0 |
| Container orchestration | Real local Docker HTTP, mock provider, signals, OOM and 20 cycles | 8 | 8 | 0 |
| **Final test executions** | Child artifact checks counted separately from eight orchestration cases | **3,060** | **3,060** | **0** |

Development/repeated diagnostic runs are excluded from this final total. The 20 container cycles are iterations within one orchestration test, not 20 additional test cases. All provider calls used synthetic mocks; no live/paid API or real credential was used. Source suites include all existing adversarial and privacy tests.

Mypy passed the configured scope on both platforms: 61 source files, `--ignore-missing-imports --python-version 3.12`. Ruff passed source/scripts `E9,F` and tests `E9`. A separate broader `--check-untyped-defs` diagnostic reported nine existing annotation/type-check errors in five files; it is not represented as a strict typing pass. CI uses the established check scope.

## Runtime, cleanup and invariants

Container startup and ready: passed; production `/health/ready` at 4892.05 ms. Across 20 cycles, ready median 4733.24 ms, range 4310.23–5260.02 ms. `/health/live`, `/health/ready`, `/version`, static assets and `/api/metadata` passed with fixed metadata responses.

Graceful shutdown: cycle median 962.07 ms, maximum 1268.38 ms. PID-1 active/idle callback SIGTERM completed in 3408.56 ms and SIGINT in 3387.98 ms, within the probe's five-second graceful deadline and the production configured deadline. All observed owned worker/resource-tracker/exec processes disappeared. The 20 cycles reaped 147 host processes, released ports, and removed their containers. Each of the two in-image suites exercised ten timeouts plus ten crashes, followed by healthy recovery and bounded saturation/cancellation. HTTP exchanges close per request; the JSON-line sink completes each write synchronously, so no queued telemetry remains to flush.

Resource test: 256 MiB / 0.5 CPU passed all 24 artifact checks with unchanged deadlines. The 64 MiB test forced an actual OOM event: 1 cgroup OOM-kill event(s), with 4 observed privacy STOP responses. OOM did not authorize raw forwarding. A container OOM flag need not mean the main service exited: the injected allocation process can be the victim; the report records both state and cgroup counters.

Privacy regression: passed, including blocked privacy before parsing, forbidden routes, bypass, crashes, and privacy revocation during quality evaluation. Quality regression: optimized failing representations never dispatched; raw fallback remains privacy-gated. Economic regression: negative net value and destroyed-cache discount remain accounted for, with compressor/latency/failure costs. Tool integrity and byte-fragmented UTF-8/SSE: passed. Stable system prefix stays exact in profitable deduplication. No planner, fallback, quality or economics algorithm was changed by RC packaging.

One ASGI process owns a bounded pool, default four empty warm workers and two callback slots. The launcher defers ASGI imports until main so spawn does not replay the application bootstrap. The signal/test launchers use the same import discipline without removing assertions. The startup and callback deadlines were not increased.

## Artifacts, security and reproducibility

Build: `0.1.0-rc.1+d8daea00083e.1790427886.dirty`; fixed epoch `1790427886`. Commit unavailable, null; dirty/unversioned true; allowlisted source SHA256 recorded. No developer paths in identity or manifest. Version comes from `siriusx_optimizer/version.py`; distribution metadata uses PEP 440 `0.1.0rc1`.

| Artifact | Bytes | SHA256 |
| --- | ---: | --- |
| `siriusx-dashboard-0.1.0-rc.1.tar.gz` | 14,651 | `0c98aadcef1e3c48004bb8d55a67f75462c4ed60967339ccd31c33f5db0fa430` |
| `siriusx_optimizer-0.1.0rc1-py3-none-any.whl` | 159,512 | `2b71d5b3578bd8d4dfee1d35737130b7e475cfd571d0651ea3681c8398bb3590` |
| `siriusx_optimizer-0.1.0rc1.tar.gz` | 204,797 | `1aec6b44deb4d12810fb42fb03a4017ef703997102ec5cef5d219f99fc9e3c1a` |
| `siriusx-image-0.1.0-rc.1.tar.gz` | 50,288,436 | `35f352c2a592b07589c6f6b73d9b8e0a44a8945036fb92d68246927727de4918` |

Local image tag: `siriusx-optimizer:0.1.0-rc.1`. Local image configuration digest: `sha256:c7335d17fbb7fd56d64a6afa9789ae8eac4b8758a28429b5e709c8d625c65455`. This is not a published registry manifest digest. Image size: 50,702,535 bytes. Multi-stage build uses the pinned Python 3.12 base, no compiler/build tooling or pip in the final environment, UID/GID 10001, root-owned application files, read-only Compose rootfs, no effective capabilities and no-new-privileges. Offline image loading is available through the image archive; it is still a blocked candidate, not deployment authorization.

Image inspection: 5,379 files checked; prohibited files/secret markers/developer paths: zero; app/dependency bytecode: zero. The pinned interpreter's 156 standard-library bytecode files remain deliberately: removing them caused startup/resource failures under the frozen limits. They contain upstream runtime code, not request data or developer caches. Release wheel/sdist/dashboard archives passed the explicit clean allowlist inspection and exclude tests, test secrets, audit temp data, .env, caches, source-control data and Codex artifacts.

Dependency vulnerabilities: Python runtime 0 known; frontend 0 dependencies/0 findings; final image raw counts **5 critical, 55 high, 104 medium, 102 low, 2 unknown**, 268 package/CVE findings in OS packages, 21 distinct high/critical CVEs. Some observed conditions are absent (MiniZip symbol, 32-bit Perl build, Archive::Tar import, systemd-homed service); installed SQLite and other components still require full security closure. Absence of a reproduced remote gateway exploit is not a complete closure determination. P1-RC-SEC-001 blocks promotion.

SBOM: succeeded, CycloneDX, 123 components: 16 Python dependencies, 0 frontend dependencies, 2 application components and 105 OS packages. Raw scans, assessment, image inspection, container report and verification summary are sidecars with hashes in the manifest.

Reproducibility: two clean allowlisted builds with identical source/config, locked dependencies, fixed epoch and pinned build tools produced identical wheel, sdist and dashboard bytes plus identical core build manifest. This was verified on Windows, not claimed across OSes. Fresh Docker-layer byte reproducibility is not established; layer creation metadata is not normalized. Scan timestamps, SBOM UUIDs and observed test reports are separate nondeterministic evidence. Cached Docker rebuilds are not presented as proof of clean image reproducibility.

Packaged dashboard browser check: rendered from the installed final runtime code on loopback; RC1 version, privacy banner and all 16 synthetic metadata rows visible; zero console warnings/errors. No prompt/output inspector or API-key field is shipped. Linux native browser validation remains unexecuted. /api/metadata returns the explicitly marked MOCK_TEST_DATA fixture; it is not automatic production telemetry.

CI: Windows/Linux source, dashboard, packaging and fresh-wheel jobs plus Linux image/artifact/privacy/signal/leak/resource checks configured. Host /proc inspection uses sudo in the container job. A pinned Trivy utility verifies its official checksum and retains findings; the strict image security gate is expected to fail while these findings remain unresolved. No remote CI run was claimed; no Git remote is present.

## Non-blocking observations and resolved diagnostics

P2 observations (4): expanded typing coverage exposes nine pre-existing annotation errors; clean image byte reproducibility is unverified; the CLI retains conservative NO_OP estimates and mock dashboard data (trusted Python integrations must supply candidates/adapters and telemetry producers); remote CI has not run. Missing Git metadata is recorded honestly with a source hash rather than an invented commit.

P3 observations (3): existing Python 3.14 return-in-finally warning; Starlette/httpx TestClient deprecation; vulnerability contact remains an owner-supplied placeholder before public release. Callback isolation contains hangs/crashes and is not hostile-code sandboxing; workers inherit ambient environment and same-user access. Keep unrelated secrets out of the service environment. Provider retention remains the provider's responsibility.

Resolved diagnostics: a restricted Windows run could not access pytest's shared temp directory and returned empty WMI command lines. Fresh workspace-local storage plus normal host inspection access passed the entire unchanged suite. A heavyweight console/test bootstrap caused spawn readiness failures; delayed imports fixed it. A cache-removal experiment slowed frozen startup/resource checks, so the pinned interpreter's standard-library bytecode was retained and the complete final image rerun passed. An initial low-memory test did not always trigger OOM; a synthetic allocation plus mandatory OOM-counter assertion now exercises actual exhaustion. Earlier failed diagnostic runs are not erased or substituted for final evidence.

**STOP: do not deploy or promote RC1 until the security admission blocker is closed and the rebuilt/rescanned artifact gates pass.**

---

# Historical audit snapshots (superseded by RC1 status above)

# SiriusX Context Optimizer — cross-platform release-gate audit

Date: 2026-09-26. This is the final cross-platform verification snapshot. **No package was built and no deployment was performed.** This gate is test evidence, not a production-readiness claim.

## Cross-Platform Release Gate

CROSS-PLATFORM RELEASE GATE: PASSED

P0: **0**. P1: **0**. Security blockers: **0 observed**. Privacy blockers: **0 observed**. Correctness blockers: **0 observed**.

| Platform | OS / Python | Python suite | Dashboard suite | Combined |
| --- | --- | ---: | ---: | ---: |
| Windows | Windows 10.0.26200.0 / Python 3.12.14 | 1,434 passed, 0 failed | 15 passed, 0 failed (Node 24.19.0) | 1,449 passed |
| Linux | Ubuntu 26.04.1 LTS on WSL2, kernel 6.18.33.2 / Python 3.14.4 | 1,434 passed, 0 failed | 15 passed, 0 failed (Node 22.22.1) | 1,449 passed |

Across both OS runs, **2,898 test executions passed and 0 failed**. The separate forkserver lifecycle rerun passed **7/7** additional tests. Windows browser checks passed in the existing Windows verification; the Linux environment had no browser executable or Playwright module, so the Linux browser check was unsupported. Dashboard unit and local HTTP-server tests ran on both systems.

The final source includes two small verification fixes. `plugins/execution.py` now annotates the sealed-name registry as `set[tuple[str, str]]`, resolving the current mypy checker error without changing runtime behavior. The Linux process-command-line assertion now calls `ps -ww`, so it examines the full argv and keeps both the marker and synthetic-secret checks intact.

### Process lifecycle and multiprocessing

The production supervisor explicitly selects `spawn`; the complete 1,434-test Python suite passed under that mode on Windows and Linux. A test-only context override exercised the same worker lifecycle cases under Linux `forkserver` and passed 7/7. Linux also exposes `fork`, but the product does not select or depend on it; no fork-mode run was attempted because inheriting the multithreaded supervisor, locks, event loops, or open resources would violate the isolation design.

On Linux, stress runs completed 100 successful callbacks, 100 timeout callbacks, and 100 crashing callbacks. A healthy callback succeeded after each group. Additional runs covered active cancellation, shutdown with an active worker, saturation and healthy recovery, a callback-created descendant, and ten repeated ASGI startup/shutdown cycles. All **388** worker PIDs observed in the Linux stress/app lifecycle probe were reaped; the final owned-child count was zero. No zombie or orphan worker was reproduced. Thread count stayed bounded from 1 at baseline to 7 at peak and returned to 1. Windows repeated the same process-return and ten ASGI lifecycle checks; its Python child registry and supervisor counts returned to baseline.

Uvicorn signal probes exercised both SIGTERM and SIGINT with four warm workers. The ASGI `lifespan.shutdown.complete` marker appeared for both signals, all four worker PIDs and the multiprocessing resource tracker disappeared, and no owned child remained. Uvicorn exited with `-15` after SIGTERM and `0` after SIGINT; these are the observed host exit codes after the lifespan cleanup.

### Fork safety and request state

The supervisor explicitly creates a `spawn` context and starts the module-level `worker_main` target. Warm workers receive only their IPC pipe while idle; callback module, function, and bounded encoded arguments arrive after a worker is leased. The upstream HTTPX client is created in the gateway process per request with `trust_env=False`, and request Authorization is passed only to the upstream exchange. No event loop, live HTTP client, provider credential, telemetry sink, or request Authorization is placed in the worker envelope. This spawn design avoids inheriting the parent's live Python locks, sockets, and event loop; the supported runtime does not select `fork`.

The worker boundary contains callback hangs, crashes, and process lifetime; it is not a hostile-code sandbox. Like other Python spawn children, a worker has the service's ambient OS environment and same-user filesystem permissions. SiriusX has no environment-based provider-key configuration, and its provider credential is request-scoped, but deployments should not put unrelated secrets in the service environment when running extension callbacks.

### Startup measurements

Hardware-dependent observations from fresh test environments; the 15-second startup ceiling was not approached.

| Measurement | Windows 3.12.14 | Ubuntu 26.04 / Python 3.14.4 WSL2 |
| --- | ---: | ---: |
| First warm worker ready | 669 ms | 307 ms |
| Four-worker pool ready | 771 ms | 470 ms |
| Replacement worker ready | 788 ms | 345 ms |
| Warm callback median / max | 14.62 / 17.92 ms | 5.21 / 7.56 ms |
| 200 ms timeout path | 208 ms | 203 ms |
| Saturation recovery to healthy callback | 934 ms | 37 ms |
| Ten ASGI start/stop cycles, median / max | 2,608 / 2,792 ms | 547 / 572 ms |

The 15-second startup value is a conservative upper bound, not a routinely observed duration. Full pool readiness remained below one second in both measurements. No callback ran synchronously from the request path.

### Cross-platform checks and remaining observations

Mypy passed 55 source files for Linux and Windows platform targets, plus the plugin package for the opposite target. Ruff passed `E9,F` across the source package and `E9` across tests on both systems. Privacy, fallback, economics, quality, telemetry, tool-chain, streaming, and adversarial tests are included in each full Python run; no provider/API calls or real credentials were used.

P2/P3 observations:

- Ubuntu 26.04 provides Python 3.14.4, not 3.12. The Linux run used the distribution's current interpreter; Windows Python 3.12.14 independently passed the complete suite, and the project declares Python `>=3.12`.
- No Linux browser/Playwright runtime was installed. Browser verification is therefore recorded from Windows only; dashboard tests and local HTTP-server checks passed on both platforms.
- Python `spawn` children retain ambient OS environment access, as described above. The application has no environment-based provider-key configuration; this remains an operator boundary for any unrelated secret variables.
- A fresh Python 3.14 import emitted a `SyntaxWarning` for the existing `return` in `plugins/supervisor.py`'s `finally` block. It did not fail tests or alter the observed cleanup behavior; this remains a cleanup item for a future Python warning-free pass. Starlette also emitted its existing `httpx` TestClient deprecation warning on both systems.

No packaging, publishing, or deployment was performed.

## Windows P1 remediation snapshot

All externally supplied synchronous callbacks use the common dispatcher and supervised one-shot workers; unisolatable callbacks remain rejected. The request path never calls `multiprocessing.Process.start()`. The ASGI lifespan prestarts four empty workers using a fixed set of bounded manager threads. Each worker receives one request over ephemeral IPC, then is killed and reaped; replacements are started outside request stages. A supervisor used without explicit application startup initiates the same bounded warmup asynchronously and waits only within its callback deadline. The AST regression enforces the no-process-start-in-`call()` boundary.

## Windows P1 remediation snapshot before the POSIX gate

Total tests: **1,449** (1,434 Python plus 15 dashboard Node tests)

Passed: **1,449**

Failed: **0**

Security blockers: **0 observed in the Windows test matrix**

Privacy blockers: **0 observed**

Correctness blockers: **0 observed in the full suite**

P0: **0**

P1: **0 observed on Windows** — app startup now absorbs cold worker creation before serving; stage deadlines and timeout/recovery regressions pass.

P2 at that earlier checkpoint: **POSIX runtime behavior had not yet been executed**. The cross-platform gate above resolves that verification limitation.

Performance concerns: **bounded startup and warm-pool capacity**. The service creates up to four idle worker processes and four bounded replenisher threads per supervisor. ASGI startup waits at most 15 seconds for readiness and fails closed if that pool cannot start. If the pool is depleted, a callback waits only through its existing deadline and uses the unchanged fallback rules. A low-level unstarted supervisor can therefore have a cold first-call timeout while its background pool warms; it does not block request preparation in `Process.start()`.

Direct synchronous callback paths outside the trusted internal registry and supervised worker: **0 found**. Unisolatable lambdas, closures, local functions, dynamic references, unsupported descriptors/state, and unsafe payloads still return fixed `CALLBACK_NOT_ISOLATABLE` metadata.

Preparation-thread exhaustion: **0 reproduced**. Request preparation and worker managers have fixed concurrency bounds.

Worker/process leaks: **0 reproduced after shutdown** across timeout, crash, cancellation, disconnect, repeated-cycle, and application-lifespan tests.

Worker/thread growth: **bounded**. Stress cases confirm a fixed warm pool, at most four manager threads, bounded active invocations, and reaping at service close.

Privacy invariant result: **Pass**. Blocked privacy and forbidden routes stopped before callback execution/dispatch; synthetic secrets stayed out of errors, logs, telemetry, files, and command lines.

Quality and tool-chain result: **Pass**. Importable isolated native-compaction test callbacks create a broken tool graph; the gateway never forwards the optimized form, sends only the original request when its route is allowed, and stops when forbidden. Separate lambda/nested-callback rejection tests remain in place.

Economic invariant result: **Pass** in the complete Python suite; economics and frozen fallback mappings were not changed in this remediation.

## Windows baseline test record

The final Python run reported **1,434 passed, 0 failed**. Dashboard tests reported **15 passed**. Mypy passed the configured 55-file source check and checked plugin modules on Windows and Linux platforms. Ruff passed `E9,F` for changed files and `E9` across tests. One existing Starlette/httpx TestClient deprecation warning remained. The dashboard UI was unchanged in this remediation.

## Callback inventory

| Entry point | Current execution mechanism | Trusted/internal? | Can block? | Killable? | Action taken |
| --- | --- | --- | --- | --- | --- |
| `gateway/pipeline.py`: analyzer | Pinned shipped `analyze_request` runs in the preparation pool; replacement references go through callback registration and supervisor | Only exact shipped analyzer is trusted | Yes, for supplied replacement | Yes, or rejected if unisolatable | Identity check; unknown replacement cannot run directly |
| `gateway/pipeline.py`: candidate/estimator source | `invoke_method(..., "__call__")` | No for supplied sources | Yes | Yes, or rejected | Registration, JSON IPC, fixed result validation, deadline/fallback |
| `gateway/pipeline.py`: evaluator and request token counter | `invoke_method` | Only sealed exact shipped implementations | Yes | Yes, or rejected | Routed to supervisor; typed results checked |
| `gateway/pipeline.py`: selected/custom strategy executor | Exact shipped strategy dispatch or `invoke_method` for any other strategy | Only exact shipped strategies | Yes | Yes, or rejected | Custom strategies execute in supervised worker; no thread fallback |
| `strategies/base.py`: custom preconditions, transform, postconditions | `invoke_method` on each extension hook | Only sealed shipped methods | Yes | Yes, or rejected | Hook calls pass through dispatcher; external strategy stays inside worker |
| `strategies/semantic_compression.py`: compressor | `invoke_method` | Supplied compressor is external | Yes | Yes, or rejected | Typed compressor adapter/result validation |
| `strategies/native_compaction.py`, `cache_align.py`: supports/compact/order hooks | `invoke_method` | Supplied adapters are external | Yes | Yes, or rejected | Capability and transformation hooks use the same supervisor |
| `structure.py`, `tokenization.py`, `context/classifier.py`: token counters | `invoke_method` or `invoke_callback` | Heuristic counter is internal; caller counter is external | Yes | Yes, or rejected | Function and method counters route through registration |
| `evaluation.py`: semantic evaluator | `invoke_method` | Supplied evaluator is external | Yes | Yes, or rejected | Invalid/unisolatable evaluator fails closed as UNKNOWN/error |
| `gateway/security.py`: security guard | `invoke_method` | Exact `SecurityPolicy` is internal; supplied guards are external | Yes | Yes, or rejected | Denial/error maps to STOP; no callback error authorizes raw fallback |
| `gateway/providers.py` / `gateway/async_transport.py`: async mock transport handler | Exact native coroutine contract with queue/concurrency bounds and `fail_after` | Approved async contract only | Yes | Cooperative cancellation only | Synchronous handlers/transports are rejected; non-cooperative coroutine behavior remains outside synchronous isolation |
| `gateway/budgets.py`: request preparation `ThreadPoolExecutor` | Fixed four-worker/64-waiter pool invokes only sealed `GatewayPipeline.prepare`; extension calls inside it use the supervisor | Internal orchestration | It can wait on a supervisor call | Worker callback is killable; pool remains bounded | Admission, stage/total budgets, cancellation, and callback bulkhead applied |
| `gateway/app.py`: AnyIO thread offload at shutdown | Calls only sealed `invoke_method(pipeline, "shutdown_plugins")` | Internal lifecycle operation | Bounded shutdown of registered services | Supervisors terminate workers | No external callback is submitted to this thread call |
| `plugins/supervisor.py` / `plugins/worker.py` | One-shot spawned worker plus bounded watchdog/admission | Supervisor is internal; handler is external | Yes | Yes, on tested Windows and Linux paths | Kill, join/reap, fixed metadata, recovery, shutdown |
| `plugins/registration.py` / `plugins/execution.py`: compatibility API | Exact importable function/method reference only, then shared supervisor | External unless exact sealed type | Yes | Yes, or rejected | Lambdas, nested functions, closures, dynamic references, descriptors, and unsupported state return `CALLBACK_NOT_ISOLATABLE`; sealed-name registry has an explicit tuple type |

The AST regression scans extension layers for direct hook calls and disallows new `ThreadPoolExecutor`, `asyncio.to_thread`, and `run_in_executor` paths outside approved internal plumbing. It passed. It is a targeted guard rather than a proof about arbitrary Python bytecode or malicious installed code.

## Windows-only residual notes at the prior checkpoint

No P0/P1 blocker was reproduced in the final Windows run. The gateway pays process-creation cost during its ASGI startup and will not accept requests until the configured warm set reports READY. Startup is bounded at 15 seconds and fails closed if workers cannot start. The warm target and four-manager-thread ceiling are fixed; each worker handles one call and is reaped before it can be leased again.

When a warm pool is depleted, a callback waits only until its configured deadline. The existing fallback controller then applies the frozen route/privacy rules. This can reduce optimization availability during bursts; it cannot trigger an unapproved raw forward. A library that invokes a supervisor before calling `startup()` lazily begins the same background warmup, so its first call may reach the deadline before a worker is ready. It still never calls `Process.start()` in the callback method.

This earlier snapshot measured Windows only and had no post-remediation startup benchmark. POSIX lifecycle results and comparable Windows/Linux measurements are now recorded in the Cross-Platform Release Gate section above.

Nested/lambda callback tests remain rejection tests. Two native tool-chain tests were updated to call importable top-level fixture callbacks and now verify the real worker result, original-request fallback, and STOP behavior. The tests do not depend on child processes mutating parent-local state, and no direct-call compatibility escape was restored.

## Changed files and reasons

| Files | Reason |
| --- | --- |
| `siriusx_optimizer/plugins/models.py`, `registration.py`, `execution.py` | Classification, metadata-only callback registration, exact trusted-type registry, common callback dispatch, rejection codes |
| `siriusx_optimizer/plugins/legacy_codec.py`, `legacy_worker.py` | Bounded closed-shape serialization, importable handler resolution, one-shot worker invocation without parent execution |
| `siriusx_optimizer/plugins/supervisor.py`, `worker.py`, `process_guard.py`, `codec.py`, `context.py` | Bounded empty-worker startup/replenishment outside request methods, one-shot leasing, hard deadlines/cancellation, IPC validation, OS containment, request-local budget scope |
| `siriusx_optimizer/plugins/adapters.py`, `plugins/__init__.py` | Existing plugin interfaces and safe result shapes run through the shared service |
| `siriusx_optimizer/gateway/pipeline.py`, `gateway/budgets.py`, `gateway/app.py` | Route callbacks through the dispatcher; prestart workers during lifespan; retain bounded prep pool and privacy/fallback checks; shut supervisors down |
| `siriusx_optimizer/gateway/security.py`, `gateway/providers.py`, `gateway/async_transport.py`, `gateway/streaming.py` | Isolate custom sync policy hooks; constrain supported native async transport callbacks and provider lifecycle |
| `siriusx_optimizer/tokenization.py`, `structure.py`, `context/classifier.py`, `evaluation.py` | Route tokenizer and semantic-evaluation extension hooks through the shared dispatcher |
| `siriusx_optimizer/strategies/base.py`, `noop.py`, `cache_align.py`, `deduplicate.py`, `prune.py`, `native_compaction.py`, `semantic_compression.py`, `model_route.py` | Seal exact shipped strategies as trusted internal; dispatch custom strategy methods and nested hooks through isolation |
| `tests/adversarial/legacy_callback_fixtures.py`, `test_legacy_callbacks.py`, `legacy_performance_probe.py` | Regression coverage for isolation, rejection, metadata privacy, cancellation, recovery, stress, architecture bypass, and overhead |
| `tests/callback_fixtures.py`, `legacy_fixtures.py`, `policy_fixture_control.py`, `conftest.py`, `tests/adversarial/conftest.py` | Importable synthetic callbacks and test-only mutable policy/worker observations required to exercise real process isolation |
| `tests/adversarial/native_fixture_callbacks.py`, `test_legacy_callbacks.py`, `test_plugin_isolation.py`, `test_plugin_gateway.py`, `test_remediation_budgets.py`, `test_remediation_tools.py`, `tests/conftest.py` | Verify warm worker lifecycle, no synchronous process start in `call()`, one-shot replacement, cleanup, bounded concurrency, isolated native tool failure, and unchanged privacy fallback |
| `AUDIT.md`, `README.md` | Current callback inventory, final test counts, worker-start lifecycle, residual limits, and release disposition |

**Current disposition: no external synchronous direct-call bypass and no P0/P1 blocker were found in the Windows or Linux test matrices. The Cross-Platform Release Gate passed. No packaging or deployment was performed.**

## Historical remediation evidence

The sections below preserve the prior economics, numeric, and tool-integrity audit for reference. Current results and release disposition are stated at the top of this file.

## Scope and frozen rules

This phase fixes correctness and execution-control hazards without adding dashboard or consumer product features. Privacy and fallback policy fields and the frozen failure mapping remain unchanged. New economic failures enter the existing optimizer-failure path; structural tool failures enter the existing quality-failure path. Both require fresh original-route permission for raw fallback. Explicit privacy or provider-route denial remains STOP.

All provider interactions use local mock transports, synthetic credentials, and TEST DATA pricing. No real API keys, paid calls, customer data, Internet pricing, or deployment was used. Seeded property tests supplement the exhaustive permission matrix; Hypothesis was not installed, so the generated checks do not claim shrinking. Generated iterations are not counted as separate pytest cases.

## Resolved findings

### C03 — P1: tool chains after native compaction

Previously, a native adapter could remove an assistant call while retaining its result. A natural-language evaluator could return PASS and allow the invalid request upstream.

`tool_integrity.py` now validates complete call/result histories independently of text quality. It rejects malformed calls, duplicate IDs, missing results, unknown result references, wrong roles, and unsupported argument representations. A multi-call assistant message and all matching results form an atomic group. A retained group must preserve its call message and results; partial removal, renamed calls, altered function definitions, and altered evidence are rejected. Complete removal is structurally allowed but still requires the planner, economic checkpoint, and evaluator.

Default chat-completions validation requires uninterrupted result messages. Explicit `ToolProtocol` configuration supports nonadjacent results, ordered results, or object arguments where the configured compatible protocol requires them. There is no guessed protocol repair. The already-supported normalized chat-completions format is retained; no claim of new vendor wire-format support is made.

Base execution returns failure with a structured **FAIL** evaluation when integrity breaks. The gateway independently checks successful executor outputs before evaluation/dispatch. The existing fallback controller controls raw forwarding. Tests cover one/multiple calls, reordered results, both missing sides, malformed entries, duplicate/unknown IDs, atomic groups, streaming history, configured protocol variants, and permission revocation. A 5,000-call ordered group verifies the indexed matching path.

### C04 — P1: post-transformation economics

Previously, the compressor could expand input from 996 to 1,956 estimated tokens while a stale projection remained profitable. The independent original oracle reproduced target cost rising from 0.002192 USD to 0.004112 USD.

Every completed optimization now carries revised economic metadata. The checkpoint recomputes target cost from the transformed request, cacheable/uncached distribution, compressor and infrastructure costs, observed/estimated latency penalties, and expected quality failure cost. Cache loss is explanatory and is never charged twice. Missing observed compressor/infrastructure costs preserve configured estimates; they are not invented as zero.

Adapters may return typed, caller-owned observations. Exact whole-request token counters override heuristic totals where configured. Whole-request counters do not establish exact cached-prefix token counts, so that path conservatively grants no invented cache credit. Heuristic counts remain explicitly estimated. Prefix reuse requires preserved static material and the same route; only CACHE_ALIGN may apply the selected reuse-probability improvement.

Revised value must be positive and meet both absolute and percentage saving thresholds and the latency ceiling. Failure is exposed as `POST_EXEC_NET_VALUE_NEGATIVE`, `POST_EXEC_SAVING_BELOW_THRESHOLD`, or the existing latency reason. Completion is still distinct from authorization: the controller rejects ineligible or missing revised economics. The gateway independently recounts overridden executor output rather than trusting claimed token diagnostics, checks before evaluation, and rechecks latency economics after evaluation.

Tests cover expansion, positive-to-negative value, retained positive value, token reduction with lost cache discount, both minimum thresholds, observed compressor cost, latency penalties, exact counting, missing checkpoints, misleading executor token claims, and permitted/forbidden fallback.

### C01 — P2: numeric overflow and unsafe extremes

JSON numeric decoding now checks Decimal magnitude before float conversion, including compatible nested extension fields. A bounded traversal also validates decoded numbers and nesting. Literal NaN/Infinity, exponent overflow/underflow, and absurd magnitudes are rejected with fixed errors before raw NO_OP/bypass forwarding.

Central helper ceilings are defensive limits, not authoritative provider prices: token counts 1 billion; monetary/rate metadata 1 trillion; latencies 86,400,000 ms; generic JSON magnitude 1 quadrillion; nonzero decimal/float magnitude below 1e-100 is rejected. Probabilities/confidences remain in [0,1], and invalid negative counts, rates, or latency remain forbidden. Per-call numeric helpers accept explicit tighter maxima.

Pricing, usage, contracts, projections, and tokenizer counts enforce these limits. Economic APIs produce a noneligible `INVALID_ESTIMATE` result for invalid numeric inputs or calculated overflow, with unknown net value. The planner cannot select these estimates. Seeded numeric property/fuzz tests cover nonfinite values, extreme integers, Decimal exponents, probability bounds, and cost products exceeding limits.

### C02 — P2: malformed incoming tool calls

The gateway validates recognized tool structures before optimization, including NO_OP and bypass paths. Invalid incoming histories return a fixed 400 response without dispatch. Direct strategies validate after their existing capability/policy preconditions and reject unsafe input through the existing failure controller. The metadata analyzer is not treated as authorization to send a tool protocol. No lossy cleanup or coercion is performed.

## Performance and execution controls

Exact duplicate detection, chunk protection, context deduplication, active-history membership, provenance conflicts/supporters, and ordered tool matching now use request-local indexes and single-pass traversal. Temporary content equality keys never enter telemetry, persistent state, exported hashes, or diagnostics. Repeated identical anchor checks reuse counts.

The async gateway offloads parsing and CPU preparation to one process-wide **four-worker** pool. At most **64** requests await admission; there is no unbounded executor queue. Waiting is asynchronous. An abandoned worker retains its slot until it actually exits. Workers prepare bodies only; upstream dispatch stays in the request task after fresh authorization. Authorization headers never enter the worker pool. Hooks receive detached request copies; evaluation and successful custom-executor output are detached as well.

`ExecutionBudgets` configures analyzer, planner, optimizer, evaluator, and total optimization limits. Defaults are 1,000 / 500 / 1,000 / 1,000 / 3,000 ms respectively. Deadline/cancellation metadata is request-local and contains no raw payload. Async deadlines abandon work promptly; cancellation prevents later worker stages and no worker can dispatch upstream. Direct synchronous preparation also checks completion against its budget.

Timeout fallback uses the existing controller and fresh route authorization when completed analyzer metadata is available. Before successful analysis, validity and token limits are unavailable, so timeout/admission failure stops conservatively rather than fabricating features or forwarding unvalidated content. Privacy or original-route revocation always stops. Tests exercise every stage, total budgets, policy revocation, late mutation, event-loop heartbeat, burst isolation, and the four-worker bound.

### Scaling evidence

Same synthetic probe, median of three runs; observations are hardware-dependent, not timing assertions. The after measurement was run separately from the full test suite.

| Operation | Units | Before ms | After ms |
| --- | ---: | ---: | ---: |
| Unique document inspection | 500 | 5.653 | 1.656 |
| Unique document inspection | 1,000 | 20.216 | 2.227 |
| Unique document inspection | 2,000 | 74.341 | 3.827 |
| Unique-claim context analysis | 500 | 36.274 | 19.756 |
| Unique-claim context analysis | 1,000 | 88.844 | 37.078 |
| Unique-claim context analysis | 2,000 | 300.415 | 70.333 |

Additional correctness regressions inspect 20,000 retrieval units, 5,000 historical claims, 5,000 tool groups, and one 5,000-call atomic group.

Remaining performance/operational concerns:

- The service holds a bounded set of empty worker processes and replenishes it with at most four manager threads. This uses additional startup memory/process handles. If all ready workers are leased, calls stay under their existing deadline and may fall back without optimization.
- Historical note: arbitrary synchronous extension work was tested on Windows in the earlier audit. The POSIX process-group cleanup gap from that snapshot is resolved by the Linux process-tree and descendant tests recorded in the Cross-Platform Release Gate section above.
- Distinct substring anchors still require work proportional to anchor count times text length. Materializing grounding evidence for every matching claim/supporter pair can require quadratic output size. Stage/total deadlines bound the gateway wait; no universal linear-time claim is made.
- Thread offloading improves event-loop responsiveness but does not remove the GIL or guarantee linear CPU throughput. Request-size limits, deployment connection limits, trusted-plugin auditing, and provider-specific budget tuning remain operational requirements.

## Changed files and reasons

| Files | Necessary change |
| --- | --- |
| `tool_integrity.py` | New independent, ephemeral tool graph and atomic-group guard |
| `post_execution.py` | New measured/estimated economic checkpoint and metadata result |
| `numeric.py` | Shared finite and magnitude validation |
| `ephemeral_index.py` | Local full-unit equality indexes without persistent fingerprints |
| `contracts.py`, `enums.py` | Bounded contract numbers; cache/latency projection metadata; explicit post-execution/invalid-estimate status |
| `pricing.py`, `economics.py`, `strategy_estimator.py`, `planner.py` | Numeric validation and noneligible invalid estimates; retain probability-weighted Decimal economics |
| `tokenization.py`, `structure.py` | Bounded counter results and indexed exact duplicate detection |
| `evaluation.py`, `fallback.py` | Avoid repeated anchor scans; require eligible revised economics before use, retaining frozen routing semantics |
| `strategies/base.py` | Tool checks, detached hooks, revised economics, observed metadata, indexed protected chunks |
| `strategies/deduplicate.py` | Indexed conservative full-unit duplicate checks |
| `strategies/semantic_compression.py`, `strategies/native_compaction.py` | Typed optional observations using existing local adapter hooks |
| `gateway/security.py` | Bounded numeric JSON decoding and nested validation |
| `gateway/budgets.py` | Bounded process-wide offloading, cancellation and stage/total budgets |
| `gateway/pipeline.py`, `gateway/app.py` | Independent post-execution guards, fresh measurements/privacy gates, detached inputs, budgeted async preparation |
| `context/classifier.py`, `context/active_state.py`, `context/provenance_ledger.py`, `context/query_rewriter.py` | Remove demonstrated repeated context/claim/membership scans without promoting model claims |
| `tests/adversarial/test_remediation_*.py` (five files) | 97 additional safety, economics, numeric, timeout/concurrency and scaling regressions |
| `AUDIT.md` | Replace prior open-findings disposition with this reproducible re-audit |

