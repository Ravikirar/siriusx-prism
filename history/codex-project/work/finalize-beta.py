"""Release/report writer; reads test evidence and metadata only. No provider IO."""
from pathlib import Path
from dataclasses import asdict
from datetime import datetime, timezone
import hashlib
import json
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
import zipfile

root=Path(__file__).resolve().parent.parent
beta=root/'outputs/siriusx-beta'
release=root/'outputs/releases/v0.1.0-beta.1'
sys.path.insert(0,str(beta))
from siriusx_beta.config import BetaConfig

def hash_file(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def xml_stats(path):
    value=ET.parse(path).getroot()
    cases=value.findall('.//testcase')
    result={'tests':len(cases),'failures':sum(case.find('failure') is not None for case in cases),
            'errors':sum(case.find('error') is not None for case in cases),
            'skipped':sum(case.find('skipped') is not None for case in cases)}
    assert result['failures']==result['errors']==result['skipped']==0,(path,result)
    return result

checks={}
def check(name,value):
    checks[name]=bool(value)
    assert value,name

identity=json.loads((root/'outputs/releases/v0.1.0-rc.1/RELEASE_IDENTITY.json').read_text())
baseline=json.loads((beta/'FROZEN_BASELINE.json').read_text())
for name,digest in identity['files_sha256'].items():
    for label,parent in (('source',root/'outputs/siriusx'),('release',root/'outputs/releases/v0.1.0-rc.1')):
        check(f'rc1_{label}:{name}',hash_file(parent/name)==digest)
for name,digest in baseline['files'].items():check('frozen_copy:'+name,hash_file(beta/name)==digest)

full=xml_stats(root/'work/beta-host-final-suite.xml')
windows=xml_stats(root/'work/beta-final-tests.xml')
linux=xml_stats(root/'work/beta-linux-results/beta-linux.xml')
frontend=xml_stats(root/'work/beta-linux-results/frozen-dashboard.xml')
beta_frontend=xml_stats(root/'work/beta-linux-results/beta-dashboard.xml')
check('full_regression_batch',full['tests']==1566)
check('final_windows_beta',windows['tests']==95)
check('final_linux_beta',linux['tests']==95)
check('frontend_suites',frontend['tests']==16 and beta_frontend['tests']==5)
core=json.loads((root/'work/beta-linux-results/core-image.json').read_text())[0]
image=json.loads((root/'work/beta-linux-results/beta-image.json').read_text())[0]
check('frozen_image',core['Id']==identity['container_image_digest'])
check('frozen_layers_retained',image['RootFS']['Layers'][:len(core['RootFS']['Layers'])]==core['RootFS']['Layers'])
check('beta_version',image['Config']['Labels']['org.opencontainers.image.version']=='0.1.0-beta.1')
check('unprivileged_image',image['Config']['User']=='10001:10001')
check('no_baked_provider_credential',not any(v.split('=')[0] in {'GEMINI_API_KEY','INCEPTION_API_KEY','OPENAI_API_KEY','AUTHORIZATION'} for v in image['Config']['Env']))
compose=json.loads((root/'work/beta-linux-results/compose.json').read_text())['services']['beta']
check('private_publish',all(v['host_ip']=='127.0.0.1' for v in compose['ports']))
check('read_only_root',compose['read_only'])
check('no_persistent_logs',compose['logging']['driver']=='none')
check('capabilities_dropped','ALL' in compose['cap_drop'])
check('no_new_privileges',any('no-new-privileges' in v for v in compose['security_opt']))
flags=json.loads((beta/'run/controls.json').read_text())
check('live_not_approved',flags['live_approved'] is False)
check('no_enrolled_real_clients',json.loads((beta/'run/auth-verifiers.json').read_text())=={})
parent=json.loads((root/'outputs/STAGING_BUDGET_LEDGER.json').read_text())
pin=json.loads((beta/'PARENT_LEDGER_PIN.json').read_text())
check('historical_ledger_unchanged',hash_file(root/'outputs/STAGING_BUDGET_LEDGER.json')==pin['sha256'])
check('historical_budget',parent['cumulative_attempts']==145 and parent['charged_or_reserved_usd']=='0.20914973')
check('no_actual_beta_ledger_or_telemetry',not (beta/'run/spend.sqlite3').exists() and not (beta/'run/metadata.jsonl').exists())
command_state=root/'work/beta-command-verification'
python=root/'work/rc1-final-wheel/Scripts/python.exe'
for command in ('initialize','rollback','shutdown'):
    result=subprocess.run([str(python),'-m','siriusx_beta.cli',command,'--state',str(command_state)],cwd=beta,
        capture_output=True,text=True,check=True)
    check('cli_'+command,result.returncode==0)
command_flags=json.loads((command_state/'controls.json').read_text())
check('cli_rollback_shutdown_effect',not command_flags['optimization_enabled'] and command_flags['shutdown'] and not command_flags['live_approved'])

verification=release/'verification';verification.mkdir(parents=True,exist_ok=True)
for source,name in ((root/'work/beta-host-final-suite.xml','windows-full-regression.xml'),
                    (root/'work/beta-final-tests.xml','windows-final-beta.xml'),
                    (root/'work/beta-linux-results/beta-linux.xml','linux-final-beta.xml'),
                    (root/'work/beta-linux-results/frozen-dashboard.xml','frozen-dashboard.xml'),
                    (root/'work/beta-linux-results/beta-dashboard.xml','beta-dashboard.xml')):
    shutil.copyfile(source,verification/name)
counts={'frozen_python':1476,'final_beta_python':95,'unique_python':1571,'frontend':21,
        'unique_tests':1592,'passed':1592,'failed':0,'linux_repeat_beta':95,
        'combined_batch_tests':1566,'combined_batch_failures':0}
state={'version':'0.1.0-beta.1','preflight':'READY','live_beta':'NOT_STARTED',
    'controlled_private_beta':'BLOCKED_PENDING_EXPLICIT_APPROVAL_AND_CACHE_EVIDENCE',
    'provider_calls_new':0,'provider_spend_new_usd':'0','historical_attempts':145,
    'historical_reserved_usd':'0.20914973','total_cap_usd':'1.00','remaining_reserved_budget_usd':'0.79085027',
    'beta_image':image['Id'],'core_image':core['Id'],'tests':counts,
    'security_blockers_observed_in_tested_scope':0,'privacy_blockers_observed_in_tested_scope':0,
    'correctness_blockers_observed_in_tested_scope':0,'production_ready':False,
    'checks_passed':sum(checks.values()),'checks_failed':sum(not v for v in checks.values()),
    'checks':checks,'timestamp_utc':datetime.now(timezone.utc).isoformat()}
(verification/'preflight-verification.json').write_text(json.dumps(state,indent=2),encoding='utf-8')
(release/'default-beta-config.json').write_text(json.dumps(asdict(BetaConfig()),indent=2),encoding='utf-8')
shutil.copyfile(beta/'README.beta.md',release/'README.md')
shutil.copyfile(beta/'compose.beta.yaml',release/'compose.source-layout.yaml')
shutil.copyfile(beta/'FROZEN_BASELINE.json',release/'FROZEN_BASELINE.json')
attachment=Path('C:/Users/Admin/.codex/attachments/0cca9539-d8f2-44c4-8a56-9f50a9a05a84/Pasted text.txt')
(release/'STAGE_7_REQUEST.md').write_text(attachment.read_text(encoding='utf-8'),encoding='utf-8')

report=f'''# SiriusX Prism 0.1.0-beta.1 — private beta pre-flight

**PRIVATE BETA PRE-FLIGHT: READY**

**CONTROLLED PRIVATE BETA: BLOCKED** — live execution is not approved, the historical 145-attempt allocation is exhausted, and unknown cache accounting prevents positive economic eligibility for the calibrated 10–40% duplicate templates under the conservative beta policy. No live beta or 100-request batch has begun. No production-ready or public marketing claim is made.

## Release and verification

The beta operational layer is isolated in `siriusx-beta/` and packaged in `releases/v0.1.0-beta.1/`. Frozen RC1 source and artifacts were never edited. {len(identity['files_sha256'])} frozen inventory files were checked in both source and release; all {len(baseline['files'])} copied baseline files also remain identical. The image retains the exact frozen parent layers.

Beta image: `{image['Id']}`. Frozen core image: `{core['Id']}`. The operational release/health/telemetry version is 0.1.0-beta.1; the inherited core distribution is still 0.1.0-rc.1.

| Verification | Result |
|---|---:|
| Full Windows combined regression batch | 1,566 passed, 0 failed |
| Final beta Windows suite, including acceptance/rollback and active cancellation tests | 95 passed, 0 failed |
| Unique Python coverage: frozen 1,476 + final beta 95 | 1,571 passed |
| Packaged beta image, Linux, network disabled, UID 10001, read-only root | 95 passed (repeat coverage) |
| Frozen dashboard / beta dashboard | 16 / 5 passed |
| Unique Python + frontend total | **1,592 passed, 0 failed** |
| Integrity / deployment / operator-command checks | {sum(checks.values())} passed, 0 failed |
| New live provider calls / new reserved spend | **0 / $0** |
| Known P0/P1 defects found in this tested synthetic scope | None observed |

The first restricted Windows attempt could not inspect a worker command line through CIM. The unchanged check passed with host inspection permissions, and the subsequent full combined host run passed. A wall-clock test initially assumed the cache rejection would occur before a latency rejection; under load the 500 ms guard correctly rejected earlier. The final test checks original forwarding and negative candidate value under either applicable hard gate. Final review found a gap in the new beta adapter: it checked client disconnect before generation but did not actively cancel native IO during the call. This was documented and fixed in the beta operational layer before live execution; targeted tests verify cancellation, response cleanup, scrubbed keys and retained reservations. No frozen runtime defect was discovered or modified. One inherited FastAPI TestClient deprecation warning remains, with no dependency changes.

JUnit evidence and the content-blind check inventory are in `releases/v0.1.0-beta.1/verification/`. Distinct-test counts do not double-count the Linux repeat or beta reruns.

## Prepared controls

Loopback/private-container publishing; hidden key input; salted scrypt access verifiers; operator template allowlists; revocation rechecked at every dispatch; 4 requests/minute/client; 1 active request and 2 queued; 5-second pending/body deadline; frozen killable one-shot worker supervision; native provider operations bounded to 30 seconds; 2 KiB incoming template and 64 KiB result bounds; and no automatic retries are configured and tested.

SQLite reservations are committed before every native count or generation dispatch. Per-request/hour/day/total limits are $0.02/$0.10/$0.25/$1.00, with the historical $0.20914973 included in the total. Failed or canceled attempts retain reservations. The historical metadata ledger is hash-pinned and rechecked before dispatch; changed history fails closed. The hard cap applies to configured estimated/reserved spend, not a verified invoice ceiling. Diagnostic count fees and invoices remain unreconciled.

Only the previously tested nine public synthetic templates are allowlisted. Client-supplied prompts/documents/extensions are rejected. Internal/development customer-content adapters are not enabled. NO_OP and exact, permissioned full-unit DEDUPLICATE are the only strategies; lossy transformations, routing, pruning and native compaction remain absent from this path.

Deterministic numeric/negation/constraint/template/JSON/tool/provenance/protected-anchor checks run before any transformed representation is sent, including to countTokens. The frozen planner/executor/evaluator/fallback rules remain in use. Native counts are bound to the actual validated transformed body, and a second economic reprice immediately before generation includes reservation time, full measured preparation, modelled execution and configured latency penalty. Rollback is rechecked after reservation and selects the original within a reservation that already covers its upper cost.

The metadata dashboard shows request outcomes, before/after counts, strategies, gross/execution/preflight/net models, zero-latency sensitivity, added latency percentiles, quality/fallbacks and observed cohorts. Negative values remain visible. Cached input and missing TTFT deltas stay unknown, not zero. No raw content, provider keys, access tokens, embeddings, tool payloads or stack traces enter the telemetry schema. Authentication secrets are never baked into images or dashboard HTML.

## Failure injection

| Event | Result |
|---|---|
| Provider timeout | Fixed timeout error; retained reservation; no retry; beta stop |
| Provider 429 / 500 / invalid credentials | Fixed upstream error; response body discarded; no secret echo or retry; beta stop |
| Network disconnect / interrupted SSE | Fixed failure or cancellation; response cleanup; no fabricated completion |
| Client disconnect before/during generation | No new generation after disconnect; active IO canceled and closed; reservations retained |
| Optimizer exception | Frozen raw fallback only with current permitted original route |
| Evaluator exception | Same frozen routing gate; transformed body withheld |
| Quality / integrity failure | Transformed body never sent; permitted raw only; beta stops on quality failure |
| Worker timeout / crash | Kill/reap and bounded recovery verified |
| Worker saturation / queue deadline | Structured capacity refusal; bounded admission |
| Spending cap | BETA_SPEND_LIMIT_REACHED before provider dispatch |
| Privacy / route revocation and user bypass | STOP; bypass cannot defeat either hard gate |
| Rollback after spend reservation | Original body chosen; stale optimized body never dispatched |
| Native SSE UTF-8/event fragmentation | All split positions and 100 seeded chunkings retain Unicode/content; malformed/truncated streams fail |

## Live beta measurements — not started

| Metric | Current value |
|---|---:|
| Requests attempted / eligible / optimized / NO_OP | 0 / 0 / 0 / 0 |
| Fallbacks / failures / provider errors | 0 / 0 / 0 |
| Original / forwarded / removed input tokens | 0 / 0 / 0 |
| Weighted token reduction | N/A — no beta samples |
| Baseline / optimized provider cost | Not measured |
| Provider gross saving / percentage | Not measured |
| SiriusX execution / diagnostic cost | Not measured |
| Modelled net saving / percentage | Not measured |
| Median / P95 added latency | N/A |
| TTFT delta | N/A — no paired beta baseline |
| Quality PASS / WARN / FAIL | 0 / 0 / 0 |
| Privacy / tool-integrity / secret incidents | No live observations; injected tests passed |
| New beta spend | $0 |
| Historical charged or reserved spend | $0.20914973, 145 attempts |
| Remaining reservation budget under $1 total | $0.79085027 |
| Results by size / density | No beta observations |
| Best / median / worst accepted case | N/A |
| P10 / P50 / P90 saving | N/A |
| Rejection fractions | N/A — no live cohort |
| Break-even size / density / execution / latency valuation | Not established by beta data |

The old Gemini input accounting calibration and nine-pair quality results remain valid separate staging evidence. The prior best case (68,249 → 41,049 tokens, $0.006800 conditional uncached gross saving) is not a beta sample, invoice reconciliation, universal average or proof of cache economics. Its earlier warm execution model excluded diagnostic count reservations; beta accounting explicitly includes them.

Inception remains separate: **Functional staging: PASSED; Economic calibration: BLOCKED BY PROVIDER ACCOUNTING**.

## Predefined live pass gate and remaining limits

The live gate is frozen before results: **100 economically eligible requests**, zero privacy/tool violations/known silent quality failures/secret incidents, no P0/P1 issue, positive aggregate gross and modelled net at the configured nonzero valuation, P95 added overhead ≤500 ms, all caps respected and frozen fallbacks/rollback verified. No discretionary sample-size exception is used. Any safety or unexpected provider/accounting event stops collection. The target does not override spend ceilings.

Defaults, measured evidence and policy choices are separately documented in `siriusx-beta/README.beta.md`. Native token preflights, auth/admission and one-shot startup can erase savings or exceed the latency ceiling. Timing ends at validated provider completion and excludes final telemetry fsync/response serialization; the execution model is not full gateway TCO. Buffered client SSE deliberately waits for output validation, so native TTFT is not client TTFT. Default 65,000-token caps exclude the largest earlier cases and limit cohort coverage. Service admission/rate state is process-local: deploy one replica/state ledger, never simultaneous Windows/container instances or legacy live runners against this allocation.

Unknown cache accounting is not normalized, treated as zero, given a fixed offset, or bypassed. The safe lower-bound calculation makes the tested admitted densities NO_OP. The 100-eligible-request target is therefore currently blocked. Reliable cache/provider billing evidence and explicit approval of a new beta attempt allocation are required before meaningful live optimization can proceed; do not silently lower safeguards or pass criteria.

One-command rollback: `siriusx-beta/beta.ps1 rollback`. Complete dispatch shutdown: `beta.ps1 shutdown`, then stop the server terminal or compose service to close connections, clear the in-process key and reap workers. Both CLI controls were exercised in a temporary pre-flight state, not the live ledger. Local enrollment/serving use hidden prompts; no user key was used during this work.

**PRIVATE BETA PRE-FLIGHT: READY** — stopping here as requested in Stage 7, section 29. No live batch, optimization dispatch, public deployment or marketing has begun.
'''
report_path=root/'outputs/PRIVATE_BETA_REPORT_0.1.0-beta.1.md'
report_path.write_text(report,encoding='utf-8')
shutil.copyfile(report_path,release/report_path.name)

latest=f'''# Stage 7 checkpoint — 0.1.0-beta.1 private pre-flight

PRIVATE BETA PRE-FLIGHT: READY. No live provider calls; explicit user approval is required before the 100-request beta. Current synthetic-only economic acceptance is blocked by unknown cache accounting; do not weaken the conservative cache gate or claim live beta passed.

Source: `outputs/siriusx-beta/`. Image: `{image['Id']}`. Frozen RC1 remains unchanged. Report: `outputs/PRIVATE_BETA_REPORT_0.1.0-beta.1.md`. Release/evidence: `outputs/releases/v0.1.0-beta.1/`. Final distinct coverage: 1,571 Python + 21 frontend tests passed; final 95 beta tests also passed in the unprivileged, network-disabled Linux image. Historical ledger remains 145 attempts / $0.20914973 under $1; no new attempt allocation is approved. Initial allowlist accepts only the nine public synthetic templates, not raw customer content. Operator defaults and hidden-key/auth/rollback/shutdown commands are in `outputs/siriusx-beta/README.beta.md`.

## Earlier checkpoints (retained)

'''
for path in (root/'CLAUDE.md',root/'outputs/claude-handoff/HANDOFF.md'):
    prior=path.read_text(encoding='utf-8') if path.exists() else ''
    if prior.startswith('# Stage 7 checkpoint'):
        prior=prior.split('## Earlier checkpoints (retained)\n\n',1)[1]
    path.write_text(latest+prior,encoding='utf-8')

archive=release/'siriusx-prism-0.1.0-beta.1-source.zip'
excluded={'run','__pycache__','.pytest_cache','.mypy_cache','.ruff_cache','node_modules'}
with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED) as stream:
    for path in sorted(beta.rglob('*')):
        if path.is_file() and not excluded.intersection(path.relative_to(beta).parts):
            stream.write(path,arcname='siriusx-beta/'+path.relative_to(beta).as_posix())
inventory={path.relative_to(release).as_posix():hash_file(path) for path in release.rglob('*')
    if path.is_file() and path.name!='RELEASE_IDENTITY.json'}
release_identity={'version':'0.1.0-beta.1','core_version':'0.1.0-rc.1','image_id':image['Id'],
    'core_image_id':core['Id'],'provider_calls_new':0,'live_approved':False,'files_sha256':inventory,
    'test_counts':counts,'report_sha256':hash_file(report_path)}
(release/'RELEASE_IDENTITY.json').write_text(json.dumps(release_identity,indent=2),encoding='utf-8')
print(json.dumps({'preflight':'READY','live_started':False,'tests':counts,'checks_passed':sum(checks.values()),
                  'image_id':image['Id'],'provider_calls_new':0}))


