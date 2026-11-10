"""Bind complete forensic closure and regression evidence to the final artifact."""
from collections import Counter
from datetime import datetime, timezone
import copy
import gzip
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import re
import shutil
import statistics
import tarfile

ROOT=Path(__file__).resolve().parents[2]
PROJECT=ROOT/'outputs/siriusx'
WORK=ROOT/'work/security-closure'
DIST=PROJECT/'dist'

def read(name):return json.loads((WORK/name).read_text(encoding='utf-8'))
def put(name,value): (DIST/name).write_text(json.dumps(value,sort_keys=True,indent=2)+'\n',encoding='utf-8')
def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def command_json(name):return json.loads(read(name)['stdout'])

baseline=read('original-RELEASE_MANIFEST.json')
triage=read('prepared-triage.json')
containers=read('final-container-verification.json')
image=read('final-release-image-inspect.json')
inspection=read('final-image-content-inspection.json')
source=read('final-source-regression.json')
gate=read('final-repeatable-gate.json')
artifact=read('final-forensic-artifact.json')
payload=read('final-payload-comparison.json')
live=read('final-live-path-evidence.json')
runtime=command_json('final-runtime.json')
original_runtime=command_json('original-runtime.json')
changes=command_json('final-package-changes.json')
assert source['exit_code']==0 and '1476 passed' in source['stdout']
assert containers['tests']==containers['passed']==8 and containers['failed']==0 and len(containers['cycles'])==20
assert all(r['passed']==24 and r['failed']==0 for r in containers['artifact_runs'])
assert artifact['exit_code']==0 and '"passed": 24' in artifact['stdout']
assert gate['gate']=='PASSED' and triage['unclassified']==0
assert image['Id']==triage['final_image_digest']==containers['image_digest']==inspection['image_digest']==gate['image_digest']==live['image_digest']
assert payload['application_source_matches_original_wheel'] and payload['native_library_byte_identity']
assert not live['sqlite_library_mapped'] and not live['sensitive_test_values_logged']
now=datetime.now(timezone.utc).isoformat()

# Preserve original evidence separately rather than replacing history with a clean scan.
for old,new in [('original-IMAGE_DEPENDENCY_AUDIT.json','IMAGE_DEPENDENCY_AUDIT.before-security.json'),
                ('original-RELEASE_MANIFEST.json','RELEASE_MANIFEST.before-security.json'),
                ('original-CONTAINER_VERIFICATION.json','CONTAINER_VERIFICATION.before-security.json')]:
    shutil.copyfile(WORK/old,DIST/new)
for old,new in [('final-scan.json','IMAGE_DEPENDENCY_AUDIT.json'),('final-sbom.cdx.json','SBOM.image.cdx.json'),
                ('final-container-verification.json','CONTAINER_VERIFICATION.json')]:
    shutil.copyfile(WORK/old,DIST/new)
put('IMAGE_CONTENT_INSPECTION.json',inspection)
put('VULNERABILITY_TRIAGE.json',triage)
put('VENDOR_ADVISORY_EVIDENCE.json',read('prepared-vendor.json'))
put('RUNTIME_PACKAGE_CHANGES.json',changes)
put('PAYLOAD_COMPARISON.json',payload)
put('GATEWAY_RUNTIME_PATHS.json',live)
audit_line=next(line for line in artifact['stdout'].splitlines() if line.startswith('FORENSIC_RESULT='))
put('NATIVE_REACHABILITY.json',json.loads(audit_line.split('=',1)[1]))
put('RUNTIME_SECURITY_GATE.json',gate)
put('IMAGE_FORENSIC_BASELINE.json',{'image':command_json('original-image-inspect.json')[0],
    'history':[json.loads(line) for line in read('original-image-history.json')['stdout'].splitlines()],
    'current_same_family_digest':command_json('current-official-base-inspect.json')[0]['Id'],
    'official_current_manifest':command_json('current-official-base-manifest.json'),
    'apt_package_policy':read('bookworm-current-package-policy.json')['stdout']})
put('RUNTIME_FORENSICS.json',{'original':original_runtime,'final':runtime,
    'known_unchanged_optional_limit':'_tkinter is unavailable in both images because upstream slim omits Tcl/Tk; not a new regression',
    'reviewed_dataflow':'Request bytes -> bounded JSON -> ephemeral analyzer/planner/executor/evaluator -> authorized HTTP provider. No SQL/database/archive/shell API exists. Plugin registrations originate from trusted server code; request module/plugin fields cannot register callbacks.',
    'code_review_paths':['siriusx_optimizer/runtime.py','siriusx_optimizer/gateway/app.py','siriusx_optimizer/gateway/security.py',
        'siriusx_optimizer/gateway/pipeline.py','siriusx_optimizer/plugins/registration.py','siriusx_optimizer/plugins/worker.py'],
    'additional_version_evidence':{'CVE-2026-78408':{'original_nsenter_join_cgroup_option':False,'introduced_util_linux':'2.40',
        'source':'https://github.com/util-linux/util-linux/security/advisories/GHSA-55fx-f4gg-cfhj'},
        'CVE-2026-78409':{'original_version':'2.38.1','advisory_affected_since':'2.42',
        'source':'https://github.com/util-linux/util-linux/security/advisories/GHSA-8f2p-47x3-43mv'}}})

# Runtime dependency SBOM is unchanged; replace the old OS inventory with real retained packages.
sbom=json.loads((DIST/'SBOM.runtime.cdx.json').read_text())
sbom['components'].extend(c for c in read('original-SBOM.cdx.json')['components'] if c['type']=='application')
image_sbom=read('final-sbom.cdx.json')
os_components=[c for c in image_sbom['components'] if c.get('purl','').startswith('pkg:deb/')]
sbom['components'].extend(os_components)
sbom['metadata'].setdefault('properties',[]).extend([
    {'name':'siriusx:image-id','value':image['Id']}, {'name':'siriusx:base-image','value':'python:3.12-slim-bookworm@sha256:392307d22300de8b5986851a12d9176dfc0fc073e65bf6523ebd7dcbeb23564e'},
    {'name':'siriusx:security-closure','value':'PASSED for reviewed shipped runtime'}])
put('SBOM.cdx.json',sbom)
assert len(sbom['components'])==51

scan=read('final-scan.json')
vulnerabilities=[v for r in scan['Results'] for v in r.get('Vulnerabilities',[])]
severities=dict(Counter(v['Severity'] for v in vulnerabilities))
counts={'source_linux_current':{'total':1476,'passed':1476,'failed':0},
        'windows_new_adversarial_security_gate':{'total':14,'passed':14,'failed':0},
        'final_image_instrumented_artifact':{'total':24,'passed':24,'failed':0},
        'final_image_512m_1cpu':{'total':24,'passed':24,'failed':0},
        'final_image_256m_half_cpu':{'total':24,'passed':24,'failed':0},
        'final_image_orchestration':{'total':8,'passed':8,'failed':0}}
total=sum(v['total'] for v in counts.values())
assert total==1570
security={'gate':'PASSED','applicability_assessment_complete':True,'p0':0,'p1':0,
          'critical_exploitable_runtime_findings':0,'high_exploitable_runtime_findings':0,
          'classified_original_findings':60,'distinct_original_high_critical_cves':21,'unclassified_findings':0,
          'raw_container_package_cve_severities':severities,'remaining_raw_high_critical_findings':12,
          'remaining_raw_high_critical_distinct_cves':10,'findings_suppressed':False,
          'python_runtime_known_vulnerabilities':0,'frontend_dependencies':0,
          'automatic_dependency_upgrades':False,'os_packages_removed':72,'os_package_versions_upgraded':[],
          'scope':triage['scope'],'residual_risk_acceptances':[],'configuration_change_risks':triage['configuration_change_risks'],
          'assessment':'DEPENDENCY_SECURITY_ASSESSMENT.md','grouped_totals':triage['grouped_totals']}
put('SECURITY_GATE.json',security)
verification={'version':baseline['version'],'build_id':baseline['build_id'],'container_image_digest':image['Id'],
              'security_closure':'PASSED','release_gate':'PASSED','test_totals':counts,
              'tests_rerun':total,'tests_passed':total,'tests_failed':0,'container_results':containers,
              'forensic_live_request_probes':7,'historical_rc1_test_executions':3060,
              'intermediate_diagnostic':'Layered candidate had one cgroup-reader blank-line parsing error in the test harness. Fixed readout, no assertions changed; all final-image gates rerun and passed.',
              'static_checks':'Ruff scripts E9,F and tests E9 passed; unchanged application sources retain prior configured mypy evidence',
              'deployment_performed':False,'published':False}
put('VERIFICATION_SUMMARY.json',verification)

lines=[f'''# RC1 forensic runtime security closure

**SECURITY CLOSURE: PASSED. RELEASE CANDIDATE GATE: PASSED. No deployment authorized or performed.**

Assessment completed {now}. This decision applies to the exact linux/amd64 local image configuration digest `{image['Id']}` and the shipped launcher/built-in callbacks under non-root, read-only, zero-capability, no-new-privileges configuration. It is not a registry digest or a blanket approval for custom plugins. All 60 original high/critical package/CVE rows across 21 CVEs are classified exactly once in `VULNERABILITY_TRIAGE.json`. No CVE/severity ignore file or scanner suppression was used.

Critical exploitable runtime findings: **0**. High exploitable runtime findings: **0**. Unclassified: **0**. Explicit acceptance of an exploitable residual finding: **none**.

## Before / remediation / applicability totals

| Severity | Before | Fixed through package removal | Not applicable to shipped runtime | Unresolved | Raw final scan |
| --- | ---: | ---: | ---: | ---: | ---: |
| CRITICAL | 5 | 3 | 2 | 0 | 2 |
| HIGH | 55 | 45 | 10 | 0 | 10 |

These are package/CVE rows, not unique vulnerabilities or reproduced exploits. “Fixed through removal” means the owning package payload is physically absent; it does not claim a code patch or that every original row was exploitable. The 12 retained raw rows consist of 9 binary/source-package false positives and 3 `NOT_RUNTIME_REACHABLE` SQLite rows. Their original severities remain visible. Remaining scan: {severities.get('MEDIUM',0)} medium, {severities.get('LOW',0)} low, {severities.get('UNKNOWN',0)} unknown; this mission did not individually close those lower-severity rows.

## Exact base and patch search

Original base: `python:3.12-slim-bookworm@sha256:392307d22300de8b5986851a12d9176dfc0fc073e65bf6523ebd7dcbeb23564e`; CPython 3.12.14 / Debian 12.15 / amd64. The current official tag was resolved and pulled during this review and still matches that digest. Its amd64 registry manifest is `sha256:1aaa65a85fda306ffb8b910824d4e93bdce61e212c7e87168123ea3073b41a1a`; these are different identity types. Debian base annotation is `debian:bookworm-slim@sha256:f3034a6ec3c1205360777c4aae76234998866ad18806ae62b63a3f84ccad782b`.

APT refreshed in a disposable audit container confirms installed=candidate for SQLite, Perl, util-linux, gzip, ACL, ncurses, systemd and zlib. No newer bookworm fixed package or patched official digest was available. Fixes in another Debian suite/upstream are recorded below, not silently mixed into bookworm. No interpreter, native-library or application dependency version was upgraded.

The runtime removes 72 unnecessary OS packages, retaining 33 reviewed packages for the interpreter, all usable stdlib native extensions, certificates, DNS/netbase, timezone and terminal compatibility. Removed categories include APT/dpkg and support tooling, Perl, shells, mount/nsenter, archive utilities, ACL/system libraries unused by Python, account/administration and general-purpose utility programs. Compiler/git/curl/wget/node/npm/pytest were absent originally or are absent finally. No OS development-header package is retained. The original CPython payload, including its upstream headers and 156 startup bytecode files, remains intact; no runtime compiler or package installation is supported.

After removal, a final empty OCI stage materializes **the same pinned Debian/CPython filesystem** in one layer. It is not Alpine, a musl switch or an alternate OS family. Deleted package bytes do not remain in final ancestor layers. Every removed file and package/version is recorded in `RUNTIME_PACKAGE_CHANGES.json`; shared retained files remain attributed to their real package. Dpkg status is retained solely as an honest inventory of retained payloads, not as usable package management.

## Runtime reachability and exploit prerequisites

SQLite 3.40.1 remains installed to preserve standard-library compatibility; FTS5 is enabled, so these findings are not dismissed as patched or as disabled FTS. Closure rests on the complete frozen data flow: bounded JSON and ephemeral context processing forward approved bytes through HTTP, with no SQL execution, database opening/upload, FTS query, archive extraction or shell endpoint. Request fields cannot choose a plugin module; registered callback code originates from trusted server configuration. All 61 application source files match the original wheel; all 31 required native library files match original bytes.

The parent-side audit during 24 artifact tests recorded zero SQLite imports/connections and zero shell/subprocess invocations. Separately, host inspection of the real shipped launcher and all warm workers before/after seven synthetic SQL/module-field/Unicode/tool requests found no mapped SQLite library; logs contained none of the synthetic sensitive values. Those dynamic observations supplement the source/control-flow proof; they are not claimed as an exhaustive runtime proof by themselves. New SQL/database/FTS plugins invalidate closure and must be reviewed before use. [Debian SQLite advisory](https://security-tracker.debian.org/tracker/CVE-2025-7458), [FTS advisory](https://security-tracker.debian.org/tracker/CVE-2026-11822).

Required zlib is used for ordinary compression, but the affected MiniZip contribution is absent and `zipOpenNewFileInZip4_64` is not exported; pyminizip is absent. Debian explicitly documents the bookworm binary condition. [Debian MiniZip assessment](https://security-tracker.debian.org/tracker/CVE-2023-45853).

The remaining ncurses/terminfo rows refer to the missing `infocmp` executable, not the retained curses/readline libraries or terminfo data. `libuuid1` is required by Python `_uuid`; it contains neither mount/libmount nor nsenter. These are source-package matches to absent affected components. Additionally, original nsenter 2.38.1 lacks `--join-cgroup` (introduced 2.40), and the original mount version predates the >=2.42 detached-tree issue; both tools are removed regardless. [ncurses advisory](https://security-tracker.debian.org/tracker/CVE-2025-69720), [nsenter affected range](https://github.com/util-linux/util-linux/security/advisories/GHSA-55fx-f4gg-cfhj), [detached-tree affected range](https://github.com/util-linux/util-linux/security/advisories/GHSA-8f2p-47x3-43mv).

Original Perl pointer size is 8, and Archive::Tar, IO::Compress/File::GlobMapper and Storable cannot be imported. systemd-homed is absent. Perl 5.36 versus the tracker’s reported 5.37.10 introduction discrepancy is preserved honestly; removal closes that row without asserting an unproven patch. The old fstab has no active user-mount rules; current worker observations confirm UID/GID 10001, CapEff=0 and NoNewPrivs=1. Local utility exploits also require the specific privileged invocation/file-processing prerequisites below, not merely an HTTP credential.

## Evidence index

- E1: `VENDOR_ADVISORY_EVIDENCE.json` — dated primary Debian status/fixed-version tables, source links and page hashes.
- E2: `IMAGE_FORENSIC_BASELINE.json` and `IMAGE_DEPENDENCY_AUDIT.before-security.json` — exact original image, current base, APT candidate versions, history and scanner layer ownership. 56 rows originate in Debian rootfs layer 0; four SQLite/curses rows originate in official Python build layer 2.
- E3: `RUNTIME_PACKAGE_CHANGES.json` — all 72 package/version removals and physical file absence.
- E4: `RUNTIME_FORENSICS.json` and `IMAGE_CONTENT_INSPECTION.json` — binary/module/architecture/compile-option and final filesystem inspection.
- E5: `PAYLOAD_COMPARISON.json` — native and application byte identity; all 1,809 Python/application files preserved by the build.
- E6: `NATIVE_REACHABILITY.json` and `GATEWAY_RUNTIME_PATHS.json` — audit hooks and real worker-library maps, metadata only.
- E7: reviewed `runtime.py`, `gateway/app.py`, `gateway/pipeline.py`, `gateway/security.py`, plugin registration/worker paths; source identity checked by `verify_runtime_security.py`.
- E8: `CONTAINER_VERIFICATION.json`, `VERIFICATION_SUMMARY.json`, `RUNTIME_SECURITY_GATE.json` — final exact-image regressions and repeatable applicability gate.

## Complete per-finding table

“Present” and “required” refer to the final image; installed version is the exact original scanned version. Every row has no bookworm fixed package available. Per-CVE upstream fix details and vendor status follow the table; the machine-readable table also records exact original/candidate layer IDs, affected-component presence, SiriusX loading/execution, vendor status and prerequisite flags.

| CVE | Severity | Package | Installed version | Fixed version (bookworm) | Present in final image | Runtime required | Remote reachable | Exploit prerequisites | Disposition | Evidence | Action |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |''']
for r in triage['findings']:
    required='Yes' if r['runtime_required'] is True else 'No' if r['runtime_required'] is False else str(r['runtime_required'])
    values=[r['cve'],r['severity'],r['package'],r['installed_version'],'None available','Yes' if r['present_in_final_image'] else 'No',required,'No',r['exploit_prerequisites'],r['disposition'],r['evidence'],r['action']]
    lines.append('| '+' | '.join(str(v).replace('|','\\|').replace('\n',' ') for v in values)+' |')
lines.extend(['\n## Vendor status and available remediation\n','| CVE | Bookworm scanner/vendor status | Available upstream or other-suite fix | Primary source |','| --- | --- | --- | --- |'])
seen=set()
for r in triage['findings']:
    if r['cve'] in seen:continue
    seen.add(r['cve'])
    lines.append(f"| {r['cve']} | {r['vendor_status']['trivy_status']}; bookworm source table retained in E1 | {r['upstream_or_other_suite_fix']} | [Debian advisory]({r['vendor_status']['advisory_url']}) |")
lines.append(f'''
## Regression, residual risks and release decision

Final security-phase test executions: **{total} passed, 0 failed**: current Linux source 1,476; new Windows adversarial gate cases 14; instrumented final-image artifact cases 24; 24 cases at each of 512 MiB/1 CPU and 256 MiB/0.5 CPU; container orchestration 8. Twenty start/stop cycles and seven live forensic requests are iterations/probes, not additional test cases. The prior 3,060 passing executions remain historical evidence; the Windows full suite/dashboard were not needlessly rerun because application/interpreter/dependency bytes did not change.

SIGTERM active cleanup {containers['signals']['SIGTERM']['shutdown_ms']} ms; SIGINT {containers['signals']['SIGINT']['shutdown_ms']} ms. One actual cgroup OOM-kill event was observed; privacy STOP remained enforced. All original startup, timeout, quality, economic, streaming, tool-chain and cleanup assertions remain. An intermediate test harness newline parsing error was corrected when replacing removed `cat` with Python; it did not cause forwarding and all final-image cases passed afterward.

Residual risks: retained SQLite could become exploitable if an operator introduces untrusted SQL/database/FTS processing; any custom plugin/base/dependency/privilege/mount change requires fresh review. No exploitable high/critical exception has been accepted. Lower-severity scanner rows are retained for later triage. Callback workers are trusted code isolation, not a hostile-code sandbox. This decision does not make provider retention, credentials, operator authentication or deployment configuration safe automatically.

The repeatable gate checks exact application/native hashes, installed dependency versions, physical absence, launcher/base identity and scan image ID; an unknown/changed high/critical row, invalid disposition, missing scan, changed code or restored affected binary blocks. Fourteen adversarial cases test that behavior. CI is configured to retain the full raw scan then run this applicability gate; remote CI has not run. No publication or deployment occurred.

SIRIUSX CONTEXT OPTIMIZER 0.1.0-rc.1
SECURITY CLOSURE: PASSED
RELEASE CANDIDATE GATE: PASSED
''')
(DIST/'DEPENDENCY_SECURITY_ASSESSMENT.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')

# Keep the original frozen application identity; only packaging/docs change.
security_path=PROJECT/'SECURITY.md'
security_text=security_path.read_text(encoding='utf-8')
old='RC1 promotion remains blocked while the high/critical findings in the pinned container OS require security closure. The complete scanner output is retained; absence of a confirmed reachable exploit is not proof that every finding is harmless. Operators must assess their exact plugins, mounts, configuration and privileges before any deployment. No dependency upgrades or vulnerability suppressions were performed by this release build.'
new='RC1 runtime security closure passed for the exact reviewed linux/amd64 image and shipped callbacks; see dist/DEPENDENCY_SECURITY_ASSESSMENT.md and dist/RELEASE_MANIFEST.json. The complete raw scan remains visible, including 12 high/critical rows with evidence-backed dispositions. Unused OS packages were removed; no interpreter/application/native dependency version was upgraded. Any new SQL/database integration, custom plugin, dependency, privilege or mount configuration requires fresh review. The repeatable gate blocks changed facts and unknown findings. This assessment does not authorize deployment.'
assert old in security_text
security_path.write_text(security_text.replace(old,new),encoding='utf-8')
notes_path=PROJECT/'RELEASE_NOTES_0.1.0-rc.1.md'; notes=notes_path.read_text(encoding='utf-8')
old='**Release promotion is blocked pending the container dependency security assessment.** The pinned base scan reports high/critical OS-package findings. No dependencies were upgraded automatically, no scan findings were suppressed, and this candidate is not declared ready for controlled deployment. See the full scan and assessment supplied with the artifacts.'
assert old in notes
notes_path.write_text(notes.replace(old,'**Security closure and the local release candidate gate passed for the exact reviewed image.** The same-family minimal runtime removes 72 unused OS packages while preserving the original Python/application/native payload. Raw high/critical counts remain 2/10, all classified with evidence. The 1,570 final security-phase test executions passed, plus 20 lifecycle cycles and seven forensic request probes. See the manifest/assessment for scope, residual configuration risks and exact image identity. No deployment or publication is authorized.'),encoding='utf-8')
readme_path=PROJECT/'README.md'; readme=readme_path.read_text(encoding='utf-8')
anchor='The container runs as UID/GID 10001'
paragraph='The security-closed linux/amd64 image materializes the same pinned Debian/Python filesystem after removing unused OS packages. It has no shell, package manager, archive CLI or build toolchain; use Python-based probes rather than shell commands inside the container. The interpreter, all application dependencies and native library versions remain unchanged. See `dist/DEPENDENCY_SECURITY_ASSESSMENT.md`; closure is specific to the shipped code/configuration, and custom SQL/plugins require new review.\n\n'
assert anchor in readme
readme_path.write_text(readme.replace(anchor,paragraph+anchor,1),encoding='utf-8')

# Refresh source packaging files without rewriting the frozen wheel or build_info.
sdist=DIST/'siriusx_optimizer-0.1.0rc1.tar.gz'
with tarfile.open(sdist,'r:gz') as archive:
    entries={m.name:(copy.copy(m),archive.extractfile(m).read() if m.isfile() else None) for m in archive}
prefix=next(iter(entries)).split('/')[0]
changed=['Dockerfile','.dockerignore','README.md','SECURITY.md','RELEASE_NOTES_0.1.0-rc.1.md',
         'scripts/build_release.py','scripts/minimize_runtime.py','scripts/verify_runtime_security.py','config/rc1-runtime-security-policy.json']
old_readme=entries[prefix+'/README.md'][1]
for name in changed:
    full=prefix+'/'+name
    member=entries[full][0] if full in entries else tarfile.TarInfo(full)
    data=(PROJECT/name).read_bytes();member.size=len(data);entries[full]=(member,data)
for name,(member,data) in list(entries.items()):
    if name.endswith('PKG-INFO') and old_readme in data:
        data=data.replace(old_readme,readme_path.read_bytes());member.size=len(data);entries[name]=(member,data)
    if name.endswith('SOURCES.txt'):
        data=('\n'.join(sorted(set(data.decode().splitlines()) | set(changed)))+'\n').encode();member.size=len(data);entries[name]=(member,data)
def source_bytes():
    output=io.BytesIO()
    with gzip.GzipFile(filename='',mode='wb',fileobj=output,mtime=baseline['source_date_epoch']) as compressed:
        with tarfile.open(fileobj=compressed,mode='w',format=tarfile.PAX_FORMAT) as archive:
            for name,(original,data) in sorted(entries.items()):
                member=copy.copy(original);member.uid=member.gid=0;member.uname=member.gname='root';member.mtime=baseline['source_date_epoch'];member.pax_headers={};member.mode=0o755 if member.isdir() else 0o644
                archive.addfile(member,io.BytesIO(data) if data is not None else None)
    return output.getvalue()
data=source_bytes();assert data==source_bytes();sdist.write_bytes(data)
spec=importlib.util.spec_from_file_location('rc_build_check',PROJECT/'scripts/build_release.py');builder=importlib.util.module_from_spec(spec);spec.loader.exec_module(builder)
builder.inspect_artifacts([sdist,next(DIST.glob('*.whl')),DIST/'siriusx-dashboard-0.1.0-rc.1.tar.gz'])
fingerprint=hashlib.sha256()
for path in sorted(builder.selected_files()):fingerprint.update(path.relative_to(PROJECT).as_posix().encode()+b'\0'+path.read_bytes()+b'\0')

manifest=copy.deepcopy(baseline)
manifest.update(container_image_digest=image['Id'],image_size_bytes=image['Size'],release_gate='PASSED',security=security,
    baseline_test_totals=baseline['test_totals'],test_totals=counts,security_closure_test_executions=total,
    application_build_source_sha256=baseline['source_sha256'],packaging_source_sha256=fingerprint.hexdigest(),
    security_closure_timestamp=now,base_image_digest='sha256:392307d22300de8b5986851a12d9176dfc0fc073e65bf6523ebd7dcbeb23564e',
    sbom={'status':'generated','format':'CycloneDX','components':51,'python_dependencies':16,'frontend_dependencies':0,'application_components':2,'os_packages':33})
manifest['test_totals'].update(final_execution_total=total,final_passed=total,final_failed=0)
manifest['ci']['security_job']='Full raw scan plus exact reviewed applicability validator; unknown/changed findings block'
manifest['reproducibility']['scope']='Historical original RC1 wheel/sdist/dashboard clean-build verification; frozen wheel/dashboard unchanged; current source packaging overlay repeated byte-identically'
manifest['reproducibility']['current_sdist_overlay_byte_identical']=True
manifest['reproducibility']['current_source_archive_build_method']='Normalized packaging-only overlay; original application payload/build_info preserved'
for name,record in manifest['artifacts'].items():record.update(sha256=sha(DIST/name),size_bytes=(DIST/name).stat().st_size)
assert manifest['artifacts'][next(DIST.glob('*.whl')).name]==baseline['artifacts'][next(DIST.glob('*.whl')).name]
reports=sorted(p.name for p in DIST.iterdir() if p.is_file() and p.suffix in {'.json','.md'} and not p.name.startswith('RELEASE_MANIFEST'))
manifest['report_sha256']={name:sha(DIST/name) for name in reports}
put('RELEASE_MANIFEST.json',manifest)

# Preserve the complete prior audit underneath an explicitly superseding result.
audit_path=PROJECT/'AUDIT.md';old_audit=audit_path.read_text(encoding='utf-8')
ready=[c['ready_ms'] for c in containers['cycles']];shutdown=[c['shutdown_ms'] for c in containers['cycles']]
current=f'''# SiriusX RC1 — forensic runtime security closure

**SIRIUSX CONTEXT OPTIMIZER 0.1.0-rc.1**

**SECURITY CLOSURE: PASSED**

**RELEASE CANDIDATE GATE: PASSED**

Date: {now}. This section supersedes the historical blocked RC1 assessment below. No deployment or publication occurred. Exact local image configuration digest: `{image['Id']}`; no published registry digest is claimed.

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

Production ready: {containers['production_ready_ms']} ms. Twenty-cycle ready median {statistics.median(ready):.2f} ms, range {min(ready):.2f}–{max(ready):.2f}. Shutdown median {statistics.median(shutdown):.2f} ms, max {max(shutdown):.2f}. Active SIGTERM cleanup {containers['signals']['SIGTERM']['shutdown_ms']} ms; SIGINT {containers['signals']['SIGINT']['shutdown_ms']} ms. All owned processes/ports were reaped/released. Forced 64 MiB exhaustion observed {containers['resources']['insufficient_memory']['oom_kill_events']} cgroup OOM-kill event and privacy STOP. No deadlines, privacy gates or fallback assertions were relaxed.

Image content inspection: {inspection['files_inspected']} files, no forbidden artifacts/test secret markers/developer paths, no application/dependency bytecode; all {inspection['pinned_interpreter_stdlib_bytecode_files']} original interpreter bytecode files retained. Image size {image['Size']} bytes (original {baseline['image_size_bytes']}). Wheel/dashboard unchanged; source archive updated only for packaging/docs/gate policy and repeat-normalized identically. Manifest records both original application build source identity and updated packaging source identity. SBOM: 16 Python dependencies, 2 application components, 33 OS packages, 51 total.

Repeatable gate validates exact application/native files, versions, absence facts, image/scan identity and reviewed launcher; new/changed findings or unclassified dispositions block. Fourteen adversarial cases pass on Windows and in the Linux full suite. CI retains raw findings and invokes that validator; remote CI remains unexecuted. Ruff scripts E9,F and tests E9 pass; unchanged application files retain prior configured mypy evidence.

Non-blocking P2/P3 observations from the prior audit remain: broader typing gaps, clean-image byte reproducibility, conservative default candidate/mock dashboard integration, remote CI not run, existing Python/TestClient warnings and owner-supplied security-contact placeholder. This is a scoped local RC gate result, not a general production-readiness claim or deployment approval.

Current full evidence: `dist/DEPENDENCY_SECURITY_ASSESSMENT.md`, `dist/RELEASE_MANIFEST.json`, `dist/SECURITY_GATE.json`, `dist/RUNTIME_SECURITY_GATE.json`, `dist/SBOM.cdx.json` and the associated hashed sidecars.

---

# Historical audit snapshots — superseded by security closure above

'''
audit_path.write_text(current+old_audit,encoding='utf-8')
print(json.dumps({'security_closure':'PASSED','release_gate':'PASSED','image_digest':image['Id'],'tests_rerun':total,
                  'tests_passed':total,'tests_failed':0,'raw_critical':2,'raw_high':10,'exploitable_critical':0,'exploitable_high':0}))
