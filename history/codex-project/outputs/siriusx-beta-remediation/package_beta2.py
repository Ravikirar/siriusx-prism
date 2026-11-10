"""Package the offline source overlay and its evidence; never activate it."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import zipfile

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT/'outputs'


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    source = OUT/'siriusx-beta2'
    destination = OUT/'releases/v0.1.0-beta.2'
    destination.mkdir(parents=True,exist_ok=True)
    files = sorted(path for path in source.rglob('*') if path.is_file() and
        not any(part in {'__pycache__','.pytest_cache','.ruff_cache','run'} for part in path.relative_to(source).parts)
        and path.suffix in {'.py','.json','.md','.html','.mjs','.css'})
    assert {path.name for path in (source/'siriusx_beta2').glob('*.py')} == {
        path.name for path in (OUT/'siriusx-beta/siriusx_beta').glob('*.py')}
    archive = destination/'siriusx-prism-0.1.0-beta.2-offline-overlay.zip'
    with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED) as stream:
        for path in files:
            stream.write(path,'siriusx-beta2/'+path.relative_to(source).as_posix())
    previous = json.loads((OUT/'releases/v0.1.0-rc.1/RELEASE_IDENTITY.json').read_text())
    evidence_files = sorted(path for path in (OUT/'siriusx-beta-remediation').iterdir()
                            if path.is_file() and path.suffix in {'.json','.xml','.md','.py'})
    report = OUT/'PRIVATE_BETA_REMEDIATION_REPORT.md'
    result = {'version':'0.1.0-beta.2','kind':'OFFLINE_OPERATIONAL_SOURCE_OVERLAY_NOT_DEPLOYED',
        'timestamp_utc':datetime.now(timezone.utc).isoformat(),'core_version':'0.1.0-rc.1',
        'frozen_core_image_id':previous['container_image_digest'],'new_container_image':None,
        'frozen_core_changed':False,'beta1_changed':False,'deployment_approved':False,
        'live_requests_new':0,'optimization_enabled':False,'next_tranche_approved':False,
        'latency_gate':'BLOCKED','cache_gate':'BLOCKED','retained_lifetime_reserved_usd':'0.30568923',
        'authoritative_state_path':'siriusx-beta/run','required_latency_ceiling_ms':500,
        'source_files_sha256':{path.relative_to(source).as_posix():digest(path) for path in files},
        'archive_sha256':digest(archive),'report_sha256':digest(report),
        'evidence_sha256':{path.relative_to(OUT).as_posix():digest(path) for path in evidence_files}}
    (destination/'RELEASE_IDENTITY.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
    (destination/'README.md').write_text('''# SiriusX Prism 0.1.0-beta.2 offline overlay

Prepared and tested, not deployed. Requires the unchanged frozen RC1 runtime.
No new container image, live traffic, optimization or tranche 2 approval.
Read ../../PRIVATE_BETA_REMEDIATION_REPORT.md before any continuation.
Cache evidence and measured local P95 still block optimization. The 500 ms
ceiling and all spend floors/caps are unchanged. Preserve the existing
siriusx-beta/run spend.sqlite3, auth, revoked tokens and shutdown controls.
Never reset a ledger merely to upgrade the version.

The archive contains operational source, public synthetic fixtures/tests and
metadata-only UI assets. No real credentials, run database, customer prompt
or provider output is included. RELEASE_IDENTITY.json pins source/evidence
hashes and the original frozen core image. It is not a production release.
''',encoding='utf-8')
    print(json.dumps({'overlay_files':len(files),'source_archive':archive.name,'live_calls':0,
                      'cache_gate':'BLOCKED','latency_gate':'BLOCKED'}))


if __name__ == '__main__':
    main()

