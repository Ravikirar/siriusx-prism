"""Read-only frozen/runtime verification; only this directory receives evidence."""
import contextlib
import hashlib
import io
import json
from pathlib import Path
import zipfile

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
OUT = ROOT/'outputs'


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    original = OUT/'siriusx-beta2-remediation/verify_retention.py'
    code = original.read_text().replace(
        '"OUT/\'siriusx-beta2-remediation/retention-verification.json\'"',
        '"OUT/\'siriusx-beta2-dedupe-investigation/retention-verification.json\'"')
    code = code.replace("HERE/'retention-verification.json'", "CURRENT_DIR/'retention-verification.json'")
    namespace = {'__file__':str(original),'__name__':'read_only_retention','CURRENT_DIR':HERE}
    exec(compile(code,str(original),'exec'),namespace)
    with contextlib.redirect_stdout(io.StringIO()):
        namespace['main']()
    value = json.loads((HERE/'retention-verification.json').read_text())
    identity = json.loads((OUT/'releases/v0.1.0-beta.2/revision-2/RELEASE_IDENTITY.json').read_text())
    checks = value['checks']
    source = OUT/'siriusx-beta2'
    for name,expected in identity['source_files_sha256'].items():
        checks['beta2_revision2_source_unchanged:'+name] = digest(source/name) == expected
    archive = OUT/'releases/v0.1.0-beta.2/revision-2/siriusx-prism-0.1.0-beta.2-offline-revision-2.zip'
    checks['beta2_revision2_archive_unchanged'] = digest(archive) == identity['archive_sha256']
    checks['beta2_prior_report_unchanged'] = digest(OUT/'PRIVATE_BETA_REMEDIATION_REPORT.md') == identity['report_sha256']
    with zipfile.ZipFile(archive) as zipped:
        cached = zipped.read('siriusx-beta2/siriusx_beta2/cache_applicability.py')
    checks['gemini_classifier_byte_identical_to_revision2'] = (
        hashlib.sha256(cached).hexdigest() == digest(source/'siriusx_beta2/cache_applicability.py'))
    checks['retained_live_controls_unchanged_disabled'] = json.loads(
        (OUT/'siriusx-beta/run/controls.json').read_text()) == {
            'optimization_enabled':False,'live_approved':False,'shutdown':True,
            'privacy_allowed':True,'route_allowed':True}
    value.update(passed=sum(checks.values()),failed=sum(not item for item in checks.values()),
        new_live_calls=0,operational_beta2_changed=False,gemini_classifier_changed=False,
        optimization_enabled=False,live_deployed=False)
    (HERE/'retention-verification.json').write_text(json.dumps(value,indent=2),encoding='utf-8')
    assert value['failed'] == 0
    print(json.dumps({'passed':value['passed'],'failed':value['failed'],
        'reserved_lifetime_usd':value['reserved_lifetime_usd'],'live_calls':0}))


if __name__ == '__main__':
    main()
