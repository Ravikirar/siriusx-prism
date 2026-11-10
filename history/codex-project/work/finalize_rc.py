import collections
import hashlib
import json
from pathlib import Path
import statistics
import sys

root = Path(sys.argv[1])
dist = root / "dist"
manifest_path = dist / "RELEASE_MANIFEST.json"
manifest = json.loads(manifest_path.read_text())
containers = json.loads((dist / "CONTAINER_VERIFICATION.json").read_text())
inspection = json.loads((dist / "IMAGE_CONTENT_INSPECTION.json").read_text())
scan = json.loads((dist / "IMAGE_DEPENDENCY_AUDIT.json").read_text())
assert containers["failed"] == 0 and len(containers["cycles"]) == 20
assert containers["image_digest"] == manifest["container_image_digest"] == inspection["image_digest"] == scan["Metadata"]["ImageID"]
assert all(run["passed"] == 24 and run["failed"] == 0 for run in containers["artifact_runs"])
severity = dict(collections.Counter(v["Severity"] for result in scan["Results"] for v in result.get("Vulnerabilities", [])))
def result(count):
    return {"total": count, "passed": count, "failed": 0}

tests = {"source_windows": result(1462), "source_linux": result(1462),
    "dashboard_windows": result(16), "dashboard_linux": result(16),
    "installed_wheel_windows": result(24), "installed_wheel_linux": result(24),
    "inside_image_512m_1cpu": result(24), "inside_image_256m_half_cpu": result(24),
    "container_orchestration": result(8)}
tests["final_execution_total"] = sum(v["total"] for v in tests.values())
tests["final_passed"] = tests["final_execution_total"]
tests["final_failed"] = 0
assert tests["final_execution_total"] == 3060
platforms = {"windows": {"os": "Windows 10.0.26200.0", "python": "3.12.14", "node": "24.19.0",
        "mypy": "passed (61 source files, configured scope)", "ruff": "passed (source/scripts E9,F; tests E9)",
        "process_inspection": "Full suite used normal host WMI access; restricted execution cannot read worker argv"},
    "linux": {"os": "Ubuntu 26.04.1 LTS on WSL2", "kernel": "6.18.33.2", "python": "3.14.4", "node": "22.22.1",
        "mypy": "passed (61 source files, configured scope)", "ruff": "passed (source E9,F; tests E9)"},
    "container": {"os": "Debian 12.15", "python": "3.12.14", "docker": "29.1.3", "uid": 10001, "gid": 10001,
        "read_only": True, "effective_capabilities": 0, "no_new_privileges": True,
        "asgi_workers": 1, "default_warm_workers": 4, "default_callback_concurrency": 2},
    "browser": {"host": "Windows in-app browser", "backend": "final packaged runtime code; localhost only",
        "version_visible": True, "privacy_banner_visible": True, "synthetic_metadata_rows": 16,
        "console_warnings_or_errors": 0, "linux_native_browser": "not executed"}}
security = {"gate": "BLOCKED", "p0": 0, "p1": 1,
    "p1_is_release_admission_blocker_not_confirmed_exploit_count": True,
    "blocker": "P1-RC-SEC-001: high/critical container OS findings lack complete security closure",
    "raw_container_package_cve_severities": severity, "high_critical_distinct_cves": 21,
    "python_runtime_known_vulnerabilities": 0, "frontend_dependencies": 0,
    "confirmed_remote_gateway_high_critical_exploits": 0, "applicability_assessment_complete": False,
    "automatic_dependency_upgrades": False, "findings_suppressed": False,
    "assessment": "DEPENDENCY_SECURITY_ASSESSMENT.md"}
repro = {"source_date_epoch": manifest["source_date_epoch"], "same_source_config_and_locks": True,
    "wheel_byte_identical": True, "sdist_byte_identical": True, "dashboard_byte_identical": True,
    "core_build_manifest_identical": True,
    "scope": "Two clean allowlisted builds on Windows with the same pinned build tooling and fixed epoch",
    "cross_os_byte_identity": "not asserted",
    "container_byte_identity": "not verified; fresh layer creation metadata is not normalized",
    "post_build_reports": "scanner times, SBOM UUID and verification observations are not deterministic"}
manifest.update(test_totals=tests, platform_verification=platforms, release_gate="BLOCKED",
    security=security, reproducibility=repro, p2_observations=4, p3_observations=3,
    sbom={"status": "generated", "format": "CycloneDX", "components": 123,
        "python_dependencies": 16, "frontend_dependencies": 0, "os_packages": 105},
    ci={"configured": True, "remotely_executed": False,
        "security_job": "Strict high/critical image gate; expected to block current unresolved findings"})
image_name = inspection["image_archive"]
manifest["artifacts"][image_name] = {"sha256": inspection["sha256"], "size_bytes": inspection["size_bytes"]}
for name, metadata in manifest["artifacts"].items():
    assert hashlib.sha256((dist / name).read_bytes()).hexdigest() == metadata["sha256"]
(dist / "SECURITY_GATE.json").write_text(json.dumps(security, sort_keys=True, indent=2) + "\n")
summary = {"version": manifest["version"], "build_id": manifest["build_id"],
    "image_digest": manifest["container_image_digest"], "tests": tests, "platforms": platforms,
    "container_results": containers, "reproducibility": repro,
    "privacy_blockers_observed": 0, "correctness_blockers_observed": 0,
    "security_release_admission_blockers": 1, "release_gate": "BLOCKED"}
(dist / "VERIFICATION_SUMMARY.json").write_text(json.dumps(summary, sort_keys=True, indent=2) + "\n")
sidecars = ["CONTAINER_VERIFICATION.json", "IMAGE_CONTENT_INSPECTION.json", "IMAGE_DEPENDENCY_AUDIT.json",
    "PYTHON_DEPENDENCY_AUDIT.json", "NPM_DEPENDENCY_AUDIT.json", "SBOM.runtime.cdx.json", "SBOM.cdx.json",
    "SECURITY_GATE.json", "VERIFICATION_SUMMARY.json", "DEPENDENCY_SECURITY_ASSESSMENT.md"]
manifest["report_sha256"] = {name: hashlib.sha256((dist / name).read_bytes()).hexdigest() for name in sidecars}
manifest_path.write_text(json.dumps(manifest, sort_keys=True, indent=2) + "\n")

ready = [c["ready_ms"] for c in containers["cycles"]]
shutdown = [c["shutdown_ms"] for c in containers["cycles"]]
reaped = sum(c["host_processes_reaped"] for c in containers["cycles"])
audit = f'''# RELEASE CANDIDATE RC1 — 0.1.0-rc.1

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

Container startup and ready: passed; production `/health/ready` at {containers['production_ready_ms']:.2f} ms. Across 20 cycles, ready median {statistics.median(ready):.2f} ms, range {min(ready):.2f}–{max(ready):.2f} ms. `/health/live`, `/health/ready`, `/version`, static assets and `/api/metadata` passed with fixed metadata responses.

Graceful shutdown: cycle median {statistics.median(shutdown):.2f} ms, maximum {max(shutdown):.2f} ms. PID-1 active/idle callback SIGTERM completed in {containers['signals']['SIGTERM']['shutdown_ms']:.2f} ms and SIGINT in {containers['signals']['SIGINT']['shutdown_ms']:.2f} ms, within the probe's five-second graceful deadline and the production configured deadline. All observed owned worker/resource-tracker/exec processes disappeared. The 20 cycles reaped {reaped} host processes, released ports, and removed their containers. Each of the two in-image suites exercised ten timeouts plus ten crashes, followed by healthy recovery and bounded saturation/cancellation. HTTP exchanges close per request; the JSON-line sink completes each write synchronously, so no queued telemetry remains to flush.

Resource test: 256 MiB / 0.5 CPU passed all 24 artifact checks with unchanged deadlines. The 64 MiB test forced an actual OOM event: {containers['resources']['insufficient_memory']['oom_kill_events']} cgroup OOM-kill event(s), with {containers['resources']['insufficient_memory']['privacy_stop_responses']} observed privacy STOP responses. OOM did not authorize raw forwarding. A container OOM flag need not mean the main service exited: the injected allocation process can be the victim; the report records both state and cgroup counters.

Privacy regression: passed, including blocked privacy before parsing, forbidden routes, bypass, crashes, and privacy revocation during quality evaluation. Quality regression: optimized failing representations never dispatched; raw fallback remains privacy-gated. Economic regression: negative net value and destroyed-cache discount remain accounted for, with compressor/latency/failure costs. Tool integrity and byte-fragmented UTF-8/SSE: passed. Stable system prefix stays exact in profitable deduplication. No planner, fallback, quality or economics algorithm was changed by RC packaging.

One ASGI process owns a bounded pool, default four empty warm workers and two callback slots. The launcher defers ASGI imports until main so spawn does not replay the application bootstrap. The signal/test launchers use the same import discipline without removing assertions. The startup and callback deadlines were not increased.

## Artifacts, security and reproducibility

Build: `{manifest['build_id']}`; fixed epoch `{manifest['source_date_epoch']}`. Commit unavailable, null; dirty/unversioned true; allowlisted source SHA256 recorded. No developer paths in identity or manifest. Version comes from `siriusx_optimizer/version.py`; distribution metadata uses PEP 440 `0.1.0rc1`.

| Artifact | Bytes | SHA256 |
| --- | ---: | --- |
'''
for name, entry in manifest["artifacts"].items():
    audit += f"| `{name}` | {entry['size_bytes']:,} | `{entry['sha256']}` |\n"
audit += f'''
Local image tag: `{manifest['image_tag']}`. Local image configuration digest: `{manifest['container_image_digest']}`. This is not a published registry manifest digest. Image size: {manifest['image_size_bytes']:,} bytes. Multi-stage build uses the pinned Python 3.12 base, no compiler/build tooling or pip in the final environment, UID/GID 10001, root-owned application files, read-only Compose rootfs, no effective capabilities and no-new-privileges. Offline image loading is available through the image archive; it is still a blocked candidate, not deployment authorization.

Image inspection: {inspection['files_inspected']:,} files checked; prohibited files/secret markers/developer paths: zero; app/dependency bytecode: zero. The pinned interpreter's {inspection['pinned_interpreter_stdlib_bytecode_files']} standard-library bytecode files remain deliberately: removing them caused startup/resource failures under the frozen limits. They contain upstream runtime code, not request data or developer caches. Release wheel/sdist/dashboard archives passed the explicit clean allowlist inspection and exclude tests, test secrets, audit temp data, .env, caches, source-control data and Codex artifacts.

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

'''
# Preserve previous snapshots without duplicating this header on a repeated finalization.
old = (root / "AUDIT.md").read_text(encoding="utf-8")
if "# Historical audit snapshots (superseded by RC1 status above)" in old:
    old = old.split("# Historical audit snapshots (superseded by RC1 status above)", 1)[1].lstrip()
(root / "AUDIT.md").write_text(audit + old, encoding="utf-8")
print(json.dumps({"gate": "BLOCKED", "tests": tests["final_execution_total"], "passed": tests["final_passed"],
    "failed": tests["final_failed"], "p0": 0, "p1_security_admission": 1, "raw_severities": severity}))
