"""Read-only runtime/frozen verification; evidence output only."""
import contextlib,hashlib,io,json,zipfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
OUT=ROOT/'outputs';HERE=Path(__file__).resolve().parent


def digest(path):return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    original=OUT/'siriusx-beta-remediation/verify.py'
    # Reuse the prior reviewed assertions, directing only the evidence output
    # into this revision. Never instantiate a gateway or writable live ledger.
    code=original.read_text(encoding='utf-8').replace(
        "OUT/'siriusx-beta-remediation/retention-verification.json'",
        "OUT/'siriusx-beta2-remediation/retention-verification.json'")
    namespace={'__file__':str(original),'__name__':'offline_retention_assertions'}
    exec(compile(code,str(original),'exec'),namespace)
    with contextlib.redirect_stdout(io.StringIO()):namespace['verify']()
    value=json.loads((HERE/'retention-verification.json').read_text())
    identity=json.loads((OUT/'releases/v0.1.0-beta.2/RELEASE_IDENTITY.json').read_text())
    archive=OUT/'releases/v0.1.0-beta.2/siriusx-prism-0.1.0-beta.2-offline-overlay.zip'
    checks=value['checks']
    checks['previous_beta2_archive_unchanged']=digest(archive)==identity['archive_sha256']
    checks['previous_report_preserved']=digest(HERE/'previous-remediation-report.md')==identity['report_sha256']
    with zipfile.ZipFile(archive) as zipped:
        checks['previous_beta2_archive_source_pins_match']=all(
            hashlib.sha256(zipped.read('siriusx-beta2/'+name)).hexdigest()==expected
            for name,expected in identity['source_files_sha256'].items())
    value.update(passed=sum(checks.values()),failed=sum(not item for item in checks.values()),
        prior_benchmark_local_p95_ms=value.pop('local_p95_ms'),
        prior_benchmark_latency_gate_passed=value.pop('latency_gate_passed'))
    (HERE/'retention-verification.json').write_text(json.dumps(value,indent=2),encoding='utf-8')
    assert value['failed']==0
    print(json.dumps({'passed':value['passed'],'failed':value['failed'],
        'live_calls':0,'reserved_lifetime_usd':value['reserved_lifetime_usd']}))


if __name__=='__main__':main()
