"""Prepare Beta.2 revision 2 offline; preserve every prior release artifact."""
from datetime import datetime,timezone
import hashlib,json
from pathlib import Path
import zipfile

ROOT=Path(__file__).resolve().parents[2]
OUT=ROOT/'outputs';HERE=Path(__file__).resolve().parent


def digest(path):return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    source=OUT/'siriusx-beta2'
    destination=OUT/'releases/v0.1.0-beta.2/revision-2'
    destination.mkdir(parents=True,exist_ok=True)
    files=sorted(p for p in source.rglob('*') if p.is_file() and
        not any(part in {'__pycache__','.pytest_cache','.ruff_cache','run'} for part in p.relative_to(source).parts)
        and (p.suffix in {'.py','.json','.md','.html','.mjs','.css'} or p.name=='requirements-beta2.txt'))
    assert not any(p.suffix in {'.sqlite3','.pyd','.dll','.pem'} for p in files)
    archive=destination/'siriusx-prism-0.1.0-beta.2-offline-revision-2.zip'
    with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED) as z:
        for p in files:z.write(p,'siriusx-beta2/'+p.relative_to(source).as_posix())
    status=json.loads((HERE/'status.json').read_text())
    assert status['tests']['failed']==0 and status['tranche2_preflight']=='BLOCKED'
    core=json.loads((OUT/'releases/v0.1.0-rc.1/RELEASE_IDENTITY.json').read_text())
    previous=OUT/'releases/v0.1.0-beta.2/RELEASE_IDENTITY.json'
    evidence=sorted(p for p in HERE.iterdir() if p.is_file() and p.suffix in {'.json','.md','.py','.xml'})
    manifest={'version':'0.1.0-beta.2','offline_revision':2,
        'kind':'OFFLINE_OPERATIONAL_SOURCE_OVERLAY_NOT_DEPLOYED',
        'timestamp_utc':datetime.now(timezone.utc).isoformat(),
        'core_version':'0.1.0-rc.1','frozen_core_image_id':core['container_image_digest'],
        'frozen_core_changed':False,'beta1_changed':False,'prior_beta2_archive_preserved':True,
        'prior_revision_identity_sha256':digest(previous),'deployment_approved':False,
        'live_requests_new':0,'optimization_enabled':False,'next_tranche_approved':False,
        'latency_gate':status['latency_gate'],'cache_gate':status['cache_gate'],
        'source_files_sha256':{p.relative_to(source).as_posix():digest(p) for p in files},
        'archive_sha256':digest(archive),'report_sha256':digest(OUT/'PRIVATE_BETA_REMEDIATION_REPORT.md'),
        'evidence_sha256':{p.relative_to(OUT).as_posix():digest(p) for p in evidence},
        'dependencies':'PINNED_IN_requirements-beta2.txt_NOT_INSTALLED_IN_FROZEN_RUNTIME',
        'retained_lifetime_reserved_usd':'0.30568923','authoritative_state_path':'siriusx-beta/run',
        'required_latency_ceiling_ms':500,'new_container_image':None,'tests':status['tests']}
    (destination/'RELEASE_IDENTITY.json').write_text(json.dumps(manifest,indent=2),encoding='utf-8')
    (destination/'README.md').write_text('''# SiriusX Prism 0.1.0-beta.2 — offline revision 2

Prepared and verified, not deployed. Both latency and cache-accounting gates
remain BLOCKED. No Tranche 2 or live traffic is approved. Preserve existing
shutdown/revocation controls and the authoritative retained beta.1 ledger.

This snapshot adds formal cache classification, closed metadata, conditional
uncached accounting and the same-parameter scrypt backend. It requires the
unchanged frozen RC1 core. Pinned optional dependencies are listed in the
archive; they were tested in isolated storage, not installed into RC1.

The prior Beta.2 archive and identity in the parent directory are preserved.
This archive and RELEASE_IDENTITY.json identify the second offline revision.
Read ../../../PRIVATE_BETA_REMEDIATION_REPORT.md and the stage/qualification
evidence under ../../../siriusx-beta2-remediation/. Mock cache rules never
authorize live Gemini deduplication. No credentials or real run state are
included. This is not a production or deployable readiness declaration.
''',encoding='utf-8')
    checks={}
    with zipfile.ZipFile(archive) as z:
        checks['archive_crc_valid']=z.testzip() is None
        for name,expected in manifest['source_files_sha256'].items():
            checks['source:'+name]=digest(source/name)==expected
            checks['archive:'+name]=hashlib.sha256(z.read('siriusx-beta2/'+name)).hexdigest()==expected
    for name,expected in manifest['evidence_sha256'].items():checks['evidence:'+name]=digest(OUT/name)==expected
    checks['report_hash_valid']=digest(OUT/'PRIVATE_BETA_REMEDIATION_REPORT.md')==manifest['report_sha256']
    checks['previous_release_identity_preserved']=digest(previous)==manifest['prior_revision_identity_sha256']
    checks['archive_hash_valid']=digest(archive)==manifest['archive_sha256']
    result={'checks':checks,'passed':sum(checks.values()),'failed':sum(not v for v in checks.values()),
            'offline_revision':2,'version':'0.1.0-beta.2','deployed':False,'live_calls':0}
    (destination/'PACKAGE_VERIFICATION.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
    assert result['failed']==0
    print(json.dumps({'source_files':len(files),'checks_passed':result['passed'],
        'checks_failed':result['failed'],'deployed':False,'live_calls':0}))


if __name__=='__main__':main()
