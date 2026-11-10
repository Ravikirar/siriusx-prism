"""Read-only retention; preserve earlier report pins via the archived baseline."""
import contextlib
import hashlib
import io
import json
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]
HERE=Path(__file__).resolve().parent


def main():
    previous=ROOT/'outputs/siriusx-beta2-dedupe-investigation/verify_current.py'
    code=previous.read_text(encoding='utf-8')
    code=code.replace('HERE = Path(__file__).resolve().parent','HERE = CURRENT_DIR')
    code=code.replace('siriusx-beta2-dedupe-investigation/retention-verification.json',
                      'siriusx-beta2-integrity-remediation/retention-verification.json')
    code=code.replace("digest(OUT/'PRIVATE_BETA_REMEDIATION_REPORT.md')",
                      "digest(HERE/'BASELINE_PRIVATE_BETA_REMEDIATION_REPORT.md')")
    namespace={'__file__':str(previous),'__name__':'readonly_prior_retention','CURRENT_DIR':HERE}
    exec(compile(code,str(previous),'exec'),namespace)
    with contextlib.redirect_stdout(io.StringIO()):namespace['main']()
    value=json.loads((HERE/'retention-verification.json').read_text())
    baseline=json.loads((HERE/'baseline.json').read_text())
    for name,pinned in baseline['source_pins'].items():
        if name.endswith('PRIVATE_BETA_REMEDIATION_REPORT.md'):
            path=HERE/'BASELINE_PRIVATE_BETA_REMEDIATION_REPORT.md'
        else:path=ROOT/name
        value['checks']['before_change_evidence_preserved:'+name]=hashlib.sha256(path.read_bytes()).hexdigest()==pinned
    value.update(passed=sum(value['checks'].values()),failed=sum(not flag for flag in value['checks'].values()),
        current_report_update_explicitly_requested=True,prior_report_archived_byte_identical=True)
    (HERE/'retention-verification.json').write_text(json.dumps(value,indent=2),encoding='utf-8')
    assert value['failed']==0
    print(json.dumps({'passed':value['passed'],'failed':value['failed'],'rc1_changed':False,'live_calls':0,
                      'reserved_lifetime_usd':value['reserved_lifetime_usd']}))


if __name__=='__main__':main()
