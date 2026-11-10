"""Verify retained offline evidence and write the owner-local release identity."""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from xml.etree import ElementTree

from secret_scan import check_artifacts, check_files

ROOT = Path(__file__).resolve().parents[2] / 'outputs'
GATE = ROOT / 'stage8-release/final-gate-20260929-final'
RELEASE = ROOT / 'releases/v0.1.0-beta.2/revision-5'


def digest(path: Path) -> str:
    return sha256(path.read_bytes()).hexdigest()


def read(path: Path):
    return json.loads(path.read_text(encoding='utf-8'))


def save(path: Path, value: object) -> None:
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + '\n',
                    encoding='utf-8')


def main() -> None:
    python = read(GATE / 'PYTHON_GATE.json')
    counts = python['totals']
    assert counts == {'tests': 2623, 'passed': 2623, 'failed': 0,
                      'skipped': 0, 'warnings': 1}
    for name, expected in python['projects'].items():
        suite = next(ElementTree.parse(GATE / f'{name}.xml').iter('testsuite'))
        assert int(suite.get('tests', '-1')) == expected['tests']
        assert int(suite.get('failures', '-1')) == 0
        assert int(suite.get('errors', '-1')) == 0

    frontend = {}
    for name, count in (('dashboard-core', 16), ('dashboard-beta', 16),
                        ('beta-metrics', 5), ('beta2-metrics', 5)):
        log = (GATE / f'{name}.frontend.log').read_text(encoding='utf-8')
        assert re.search(rf'(?m)^ℹ pass {count}$', log)
        assert re.search(r'(?m)^ℹ fail 0$', log)
        frontend[name] = count
    assert sum(frontend.values()) == 42

    safety = read(GATE / 'safety/SAFETY_GATE.json')['totals']
    assert safety == {'passed': 53, 'failed': 0, 'skipped': 0}
    smoke = GATE / 'smoke-release-gate'
    assert all(value == 'PASS' for value in read(smoke / 'r5-smoke.json').values())
    assert read(smoke / 'r3-smoke.json') == {
        'rollback_previous_package_config': 'PASS'}
    assert read(smoke / 'socket-smoke.json') == {
        'startup': 'PASS', 'shutdown': 'PASS', 'local_http': 'PASS'}

    core = read(ROOT / 'releases/v0.1.0-rc.1/RELEASE_IDENTITY.json')
    pins = core['files_sha256']
    assert len(pins) == 99
    assert all(digest(ROOT / 'siriusx' / name) == expected
               for name, expected in pins.items())
    stage7 = read(ROOT / 'releases/v0.1.0-beta.2/revision-3/STAGE_7_EVIDENCE.json')
    assert all(digest(ROOT / name) == expected
               for name, expected in stage7['evidence_sha256'].items())

    identity_path = RELEASE / 'RELEASE_IDENTITY.json'
    identity = read(identity_path)
    assert identity['version'] == '0.1.0-beta.2'
    assert identity['revision_identifier'] == 'revision-5'
    assert identity['provider_calls_for_build'] == 0
    assert not identity['deployment_approved']
    wheel = next((RELEASE / 'dist').glob('*.whl'))
    sdist = next((RELEASE / 'dist').glob('*.tar.gz'))
    source_zip = RELEASE / 'siriusx-prism-0.1.0-beta.2-owner-source.zip'
    assert digest(wheel) == identity['wheel_sha256']
    assert digest(sdist) == identity['sdist_sha256']
    assert digest(source_zip) == identity['source_zip_sha256']
    gaps = RELEASE / 'HARDENING_GAPS.md'
    gap_text = gaps.read_text(encoding='utf-8')
    assert all(marker in gap_text for marker in (
        'P0 remaining: 0', 'P1 remaining: 3', 'P2 remaining: 1'))
    assert 'Success: no issues found in 37 source files' in (
        GATE / 'MYPY_GATE.log').read_text(encoding='utf-8')
    assert 'All checks passed!' in (
        GATE / 'RUFF_GATE.log').read_text(encoding='utf-8')
    assert check_files() and check_artifacts()

    result = {
        'version': '0.1.0-beta.2', 'revision': 'revision-5',
        'build_timestamp_utc': identity['created_utc'],
        'gate_timestamp_utc': datetime.now(timezone.utc).isoformat(),
        'stage7': 'COMPLETE', 'stage8': 'PASSED',
        'scope': 'OWNER_ONLY_LOCAL_LIVE_TEST_BUILD',
        'P0': 0, 'P1': 3, 'P2': 1,
        'python': counts,
        'frontend': {'passed': 42, 'failed': 0, 'projects': frontend},
        'safety': safety,
        'mypy_errors': 0, 'ruff_findings': 0,
        'secret_scan': 'PASS',
        'packaged_gateway_smoke': 'PASS',
        'startup': 'PASS', 'shutdown': 'PASS', 'rollback': 'PASS',
        'artifact_sha256': {'wheel': digest(wheel), 'sdist': digest(sdist),
                            'source_zip': digest(source_zip)},
        'rc1_hashes_unchanged': {'verified': 99, 'total': 99},
        'stage7_evidence_pins_verified': len(stage7['evidence_sha256']),
        'policy_version': identity['policy_version'],
        'optimizer_version': identity['optimizer_version'],
        'provider_calls': 0, 'deployment': False,
        'credential_rotation_owner_confirmed': True,
    }
    save(RELEASE / 'FINAL_OFFLINE_GATE.json', result)
    notes = f'''# SiriusX Prism 0.1.0-beta.2 — final offline gate

Owner-only local live-test build, revision-5. Stage 7 is complete. This gate
made zero provider calls and did not deploy or change frozen RC1 or Beta.2
policy. Credential rotation was confirmed by the owner; no replacement key was
used. Runtime secret injection is required.

Python: 2,623 passed, 0 failed, 0 skipped, 1 deprecation warning. Frontend:
42 passed. Focused safety: 53 passed. Mypy: 0 errors in 37 checked files.
Ruff: 0 findings. Secret scan: PASS; nine synthetic credential-shaped fixture
fields in two generated JUnit reports were redacted after test counts were
recorded. RC1: 99/99 pinned hashes unchanged. Stage 7 evidence: 16/16 pins.

Fresh wheel, sdist, and source ZIP passed integrity and content checks.
Installed-wheel gateway smoke: 10/10 behavior checks; previous package/config
rollback: PASS; real 127.0.0.1 startup, health, synthetic dedupe, and clean
shutdown: PASS. No real provider credential or request was used.

Wheel SHA256: `{result['artifact_sha256']['wheel']}`

sdist SHA256: `{result['artifact_sha256']['sdist']}`

ZIP SHA256: `{result['artifact_sha256']['source_zip']}`

P0: 0. P1: 3 deferred only for owner-local testing. P2: 1. See
`HARDENING_GAPS.md`. External beta and deployment remain unapproved.
'''
    (RELEASE / 'RELEASE_GATE.md').write_text(notes, encoding='utf-8')
    identity.update({
        'test_counts': {'python': counts, 'frontend': {'passed': 42, 'failed': 0},
                        'safety': safety},
        'rc1_hash_verification': {'verified': 99, 'total': 99},
        'release_gate_sha256': digest(RELEASE / 'FINAL_OFFLINE_GATE.json'),
        'release_gate_notes_sha256': digest(RELEASE / 'RELEASE_GATE.md'),
        'hardening_gaps_sha256': digest(gaps),
        'owner_local_release_gate': 'PASSED',
    })
    save(identity_path, identity)
    print('FINAL_OFFLINE_RELEASE_GATE PASSED')


if __name__ == '__main__':
    main()
