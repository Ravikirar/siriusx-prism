"""Offline read-only pin checks; write metadata only in this evidence folder."""
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import sqlite3
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
OUT = ROOT / 'outputs'


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    checks = {}
    rc1 = OUT / 'releases/v0.1.0-rc.1'
    identity = json.loads((rc1 / 'RELEASE_IDENTITY.json').read_text())
    for label, parent in [('rc1_source', OUT / 'siriusx'), ('rc1_release', rc1)]:
        for name, expected in identity['files_sha256'].items():
            checks[f'{label}:{name}'] = digest(parent / name) == expected
    revision = OUT / 'releases/v0.1.0-beta.2/revision-2'
    beta = json.loads((revision / 'RELEASE_IDENTITY.json').read_text())
    for name, expected in beta['source_files_sha256'].items():
        checks[f'operational_beta2:{name}'] = digest(OUT / 'siriusx-beta2' / name) == expected
    checks['beta2_archive_unchanged'] = digest(
        revision / 'siriusx-prism-0.1.0-beta.2-offline-revision-2.zip') == beta['archive_sha256']
    p1 = json.loads((OUT / 'siriusx-beta2-integrity-remediation/EVIDENCE_MANIFEST.json').read_text())
    checks['p1_report_unchanged'] = digest(OUT / 'PRIVATE_BETA_REMEDIATION_REPORT.md') == p1['report_sha256']
    flags = json.loads((OUT / 'siriusx-beta/run/controls.json').read_text())
    checks['live_controls_unchanged'] = flags == dict(
        optimization_enabled=False, live_approved=False, shutdown=True,
        privacy_allowed=True, route_allowed=True)
    pin = json.loads((OUT / 'siriusx-beta2/PARENT_LEDGER_PIN.json').read_text())
    checks['parent_ledger_unchanged'] = digest(OUT / 'STAGING_BUDGET_LEDGER.json') == pin['sha256']
    with sqlite3.connect((OUT / 'siriusx-beta/run/spend.sqlite3').resolve().as_uri()+'?mode=ro', uri=True) as db:
        rows = db.execute('SELECT amount FROM dispatch').fetchall()
        inherited = db.execute('SELECT amount FROM baseline').fetchall()
        admissions = db.execute('SELECT count(*) FROM admission').fetchone()[0]
    total = sum((Decimal(row[0]) for row in rows), Decimal(0)) + Decimal(inherited[0][0])
    checks['ledger_counts_unchanged'] = len(rows) == 47 and admissions == 20
    checks['lifetime_reservation_unchanged'] = total == Decimal('.30568923')
    suites = ET.parse(HERE / 'targeted-tests.xml').getroot().findall('testsuite')
    totals = {key: sum(int(s.attrib[key]) for s in suites) for key in ('tests', 'failures', 'errors', 'skipped')}
    checks['targeted_tests_passed'] = totals == dict(tests=279, failures=0, errors=0, skipped=0)
    value = dict(date='2026-09-27', checks=checks,
                 passed=sum(checks.values()), failed=sum(not v for v in checks.values()),
                 targeted_tests=totals, new_live_operations=0, reserved_lifetime_usd=str(total),
                 rc1_changed=False, operational_beta2_changed=False,
                 official_cache_minimum_tokens=None, cache_state='UNKNOWN', strategy='NO_OP',
                 p2_status='BLOCKED_BY_PROVIDER_EVIDENCE', live_controls=flags)
    (HERE / 'retention-verification.json').write_text(json.dumps(value, indent=2), encoding='utf-8')
    assert not value['failed']
    print(json.dumps({k: value[k] for k in ('passed', 'failed', 'targeted_tests', 'reserved_lifetime_usd', 'p2_status')}))


if __name__ == '__main__':
    main()
