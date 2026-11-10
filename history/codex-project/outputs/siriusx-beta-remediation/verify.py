"""Read-only retention verification; no service or network client is created."""
from dataclasses import asdict
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import sqlite3
import sys

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT/'outputs'
sys.path.insert(0,str(OUT/'siriusx-beta2'))
from siriusx_beta2.config import BetaConfig


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify():
    checks = {}
    identity = json.loads((OUT/'releases/v0.1.0-rc.1/RELEASE_IDENTITY.json').read_text())
    for label,parent in [('source',OUT/'siriusx'),('release',OUT/'releases/v0.1.0-rc.1')]:
        for name,expected in identity['files_sha256'].items():
            checks[label+':'+name] = digest(parent/name) == expected
    baseline = json.loads((OUT/'siriusx-beta/FROZEN_BASELINE.json').read_text())
    for name,expected in baseline['files'].items():
        checks['beta1_frozen_copy:'+name] = digest(OUT/'siriusx-beta'/name) == expected
    for previous in (OUT/'releases/v0.1.0-beta.1/container/siriusx_beta').glob('*.py'):
        checks['beta1_application:'+previous.name] = previous.read_bytes() == (OUT/'siriusx-beta/siriusx_beta'/previous.name).read_bytes()
    approved = json.loads((OUT/'releases/v0.1.0-beta.1/default-beta-config.json').read_text())
    current = json.loads((OUT/'siriusx-beta/run/beta_config.json').read_text())
    checks['approved_configuration_unchanged'] = asdict(BetaConfig()) == approved == current
    checks['retained_policy_source_byte_identical'] = (OUT/'siriusx-beta2/siriusx_beta2/config.py').read_bytes() == (OUT/'siriusx-beta/siriusx_beta/config.py').read_bytes()
    parent = OUT/'STAGING_BUDGET_LEDGER.json'
    pin = json.loads((OUT/'siriusx-beta2/PARENT_LEDGER_PIN.json').read_text())
    checks['historical_ledger_pin_unchanged'] = digest(parent) == pin['sha256']
    tranche_manifest = json.loads((OUT/'siriusx-beta-tranche1/evidence-manifest.json').read_text())
    for name,expected in tranche_manifest['files_sha256'].items():
        checks['existing_tranche_evidence:'+name] = digest(OUT/name) == expected
    with sqlite3.connect((OUT/'siriusx-beta/run/spend.sqlite3').resolve().as_uri()+'?mode=ro',uri=True) as db:
        rows = db.execute('SELECT amount FROM dispatch').fetchall()
        inherited = db.execute('SELECT amount FROM baseline').fetchall()
        admissions = db.execute('SELECT count(*) FROM admission').fetchone()[0]
    amount = sum((Decimal(row[0]) for row in rows),Decimal(0))
    checks['unchanged_20_real_admissions'] = admissions == 20
    checks['unchanged_47_beta_operations'] = len(rows) == 47
    checks['unchanged_tranche_reserve'] = amount == Decimal('.09653950')
    checks['unchanged_lifetime_reserve'] = inherited == [('0.20914973',)] and amount+Decimal(inherited[0][0]) == Decimal('.30568923')
    flags = json.loads((OUT/'siriusx-beta/run/controls.json').read_text())
    checks['live_permission_false'] = flags['live_approved'] is False
    checks['optimization_disabled'] = flags['optimization_enabled'] is False
    checks['shutdown_retained'] = flags['shutdown'] is True
    checks['beta2_not_activated'] = not (OUT/'siriusx-beta/run/metadata-beta2.jsonl').exists()
    summary = json.loads((OUT/'siriusx-beta-remediation/offline-latency-summary-beta2.json').read_text())
    for size in ('SMALL','MEDIUM','LARGE'):
        checks['mock_noop_100:'+size] = summary['outcomes'][size]['successful_noop'] == 100
        checks['mock_quality_100:'+size] = summary['outcomes'][size]['quality_PASS'] == 100
    result = {'checks':checks,'passed':sum(checks.values()),'failed':sum(not value for value in checks.values()),
        'new_live_provider_operations':0,'provider_operations_lifetime':192,
        'reserved_lifetime_usd':'0.30568923','retained_shutdown_flags':flags,
        'local_p95_ms':summary['all']['local_total_ms']['p95_ms'],
        'latency_threshold_ms':500,'latency_gate_passed':summary['all']['local_total_ms']['p95_ms'] <= 500,
        'cache_gate_passed':False,'next_tranche_approved':False,'rc1_changed':False}
    (OUT/'siriusx-beta-remediation/retention-verification.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
    if result['failed']:
        raise ValueError('RETENTION_VERIFICATION_FAILED')
    print(json.dumps({key:result[key] for key in ('passed','failed','new_live_provider_operations','reserved_lifetime_usd')}))


if __name__ == '__main__':
    verify()

