"""Record the offline Stage 8 gate from retained test and release evidence."""
from hashlib import sha256
import json
from pathlib import Path
import re
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT/'outputs'
HERE = Path(__file__).resolve().parent
RELEASE = OUT/'releases/v0.1.0-beta.2/revision-3'


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def junit(path):
    root = ElementTree.parse(path).getroot()
    suites = list(root.iter('testsuite'))
    assert len(suites) == 1, path
    data = suites[0].attrib
    tests, failures, errors, skipped = (int(data[name]) for name in
                                        ('tests', 'failures', 'errors', 'skipped'))
    return dict(tests=tests, passed=tests-failures-errors-skipped,
                failed=failures, errors=errors, skipped=skipped)


def main():
    files = {
        'core': 'core-tests-host.xml',
        'beta_current': 'beta-current-tests.xml',
        'staging_rc1': 'staging-rc1.xml',
        'staging_openai': 'staging-openai-economics-rc1.xml',
        'staging_inception': 'staging-inception-rc1.xml',
        'staging_gemini_economics': 'staging-gemini-economics-final.xml',
        'staging_gemini_dedup': 'staging-gemini-dedup-rc1.xml',
    }
    suites = {name: junit(HERE/file) for name, file in files.items()}
    python = {key: sum(item[key] for item in suites.values())
              for key in ('tests', 'passed', 'failed', 'errors', 'skipped')}
    assert python == dict(tests=2623, passed=2599, failed=24, errors=0, skipped=0)
    assert suites['core']['passed'] == 1476
    assert suites['beta_current']['failed'] == 24
    assert sum(suites[name]['passed'] for name in files if name.startswith('staging_')) == 312
    assert junit(HERE/'focused-core.xml')['passed'] == 7
    assert junit(HERE/'focused-beta.xml')['passed'] == 26
    mypy = (HERE/'mypy.log').read_text(encoding='utf-8')
    ruff = (HERE/'ruff.log').read_text(encoding='utf-8')
    assert re.search(r'Found 61 errors in 5 files', mypy)
    assert re.search(r'Found 63 errors\.', ruff)
    package = json.loads((RELEASE/'PACKAGE_VERIFICATION.json').read_text(encoding='utf-8'))
    assert package['passed'] == 8 and package['failed'] == 0
    core_identity = json.loads((OUT/'releases/v0.1.0-rc.1/RELEASE_IDENTITY.json').read_text(encoding='utf-8'))
    rc1 = OUT/'siriusx'
    assert len(core_identity['files_sha256']) == 99
    assert all(digest(rc1/name) == expected for name, expected in
               core_identity['files_sha256'].items())
    stage7 = json.loads((RELEASE/'STAGE_7_EVIDENCE.json').read_text(encoding='utf-8'))
    assert all(digest(OUT/name) == expected for name, expected in
               stage7['evidence_sha256'].items())
    report = dict(version='0.1.0-beta.2', revision=3,
        stage7='COMPLETE', optimized_private_beta='PASSED',
        stage8_release_hardening='BLOCKED', deployment=False,
        provider_calls_for_release_gate=0, rc1_changed=False, rc1_pinned_files_verified=99,
        python=suites, python_totals=python,
        frontend=dict(tests=37, passed=37, failed=0),
        focused=dict(tests=33, passed=33, failed=0),
        mypy=dict(errors=61, files_with_errors=5, passed=False),
        ruff=dict(findings=63, passed=False),
        build=dict(source_zip=True, wheel=True, sdist=True,
                   offline_wheel_install_import=True, integrity_checks_passed=8),
        blockers=dict(P0=3, P1=3, P2=1, P3=0),
        archived_failure_classification=dict(
            hash_bound_mini_tranche_resume=23, historical_ledger_reconciliation=1,
            waived=False))
    (RELEASE/'REGRESSION_GATE.json').write_text(
        json.dumps(report, indent=2, sort_keys=True)+'\n', encoding='utf-8')
    identity_path = RELEASE/'RELEASE_IDENTITY.json'
    identity = json.loads(identity_path.read_text(encoding='utf-8'))
    identity['release_gate_sha256'] = digest(RELEASE/'REGRESSION_GATE.json')
    identity['stage7_closure_sha256'] = digest(RELEASE/'STAGE_7_CLOSURE.md')
    identity['primary_metrics_sha256'] = digest(RELEASE/'PRIMARY_METRICS.md')
    identity['hardening_gaps_sha256'] = digest(RELEASE/'HARDENING_GAPS.md')
    identity['release_gate_notes_sha256'] = digest(RELEASE/'RELEASE_GATE.md')
    identity['regression_gate_passed'] = False
    identity_path.write_text(json.dumps(identity, indent=2, sort_keys=True)+'\n', encoding='utf-8')
    print(json.dumps(dict(python=python, frontend=37, focused=33,
                          mypy_errors=61, ruff_findings=63, rc1_changed=False,
                          stage7='COMPLETE', stage8='BLOCKED')))


if __name__ == '__main__':
    main()
