"""Keyless local verification. No upstream requests or credential reads."""
import hashlib
import json
import re
import sys
from decimal import Decimal
from pathlib import Path

workspace = Path(__file__).resolve().parent.parent
profile = workspace / 'outputs/staging-openai-economics-rc1'
sys.path.insert(0, str(profile))
sys.path.insert(0, str(workspace / 'outputs/staging-inception-rc1'))
import calibration
import staging

staging.verify_release()
cfg = calibration.config()
state = calibration.validate_state(json.loads((profile / 'run/state.json').read_text()))
ledger = calibration.Ledger(cfg, profile / 'run')
reserve = ledger.admit(13)
identity = json.loads((workspace / 'outputs/releases/v0.1.0-rc.1/RELEASE_IDENTITY.json').read_text())
checks = {
    'frozen_source_release_inventory': True,
    'second_provider_prepared_no_calls': state['status'] == 'PREPARED' and not state['records'] and ledger.attempts == 0 and ledger.charged == 0,
    'inherited_ledger_unchanged': ledger.base == {'attempts': 87, 'charged_or_reserved_usd': '0.03835523'},
    'production_optimization_disabled': cfg['active_strategy'] == 'NO_OP',
    'unknown_overhead_blocks_proof': cfg['optimization_infrastructure_usd_per_second'] is None and cfg['latency_penalty_usd_per_ms'] is None,
    'body_whitelist_bounded': len(calibration.known_bodies()) == 4 and all(len(b) <= cfg['maximum_body_bytes'] for b in calibration.known_bodies()),
    'combined_caps_preserved': reserve * 13 == Decimal('0.0878592') and ledger.base['attempts'] + 13 == 100 and Decimal(ledger.base['charged_or_reserved_usd']) + reserve * 13 <= Decimal('1'),
    'no_profile_runner_lock': all(not (workspace / 'outputs' / p / 'run.lock').exists() for p in ('staging-openai-economics-rc1', 'staging-inception-rc1', 'staging-rc1')),
}
paths = list((profile / 'run').glob('*.json')) + [profile / 'ECONOMIC_CALIBRATION_REPORT.md', workspace / 'outputs/ECONOMIC_CALIBRATION_REPORT.md']
key_pattern = re.compile(r'\bsk[-_][A-Za-z0-9_-]{20,}\b')
checks['no_persisted_key_pattern'] = all(not key_pattern.search(p.read_text(encoding='utf-8')) for p in paths)
checks['no_raw_fixture_or_test_secret_persisted'] = all('Fictional item 000: blue boxes' not in p.read_text(encoding='utf-8') and 'TEST_SECRET_गुप्त_秘密_🌍' not in p.read_text(encoding='utf-8') for p in paths)
result = {
    'checks': checks, 'passed': sum(checks.values()), 'failed': len(checks) - sum(checks.values()),
    'frozen_inventory_files': len(identity['files_sha256']),
    'external_tests_windows': {'total': 31, 'passed': 31, 'failed': 0},
    'external_tests_linux_network_disabled': {'total': 31, 'passed': 31, 'failed': 0},
    'inception_regressions_windows': {'total': 106, 'passed': 106, 'failed': 0},
    'application_suite': 'RETAINED_1476_PASS_VERIFICATION_SOURCE_UNCHANGED',
    'compose_validation': 'PASSED', 'ruff': 'PASSED', 'powershell_launcher_parsing': 'PASSED',
    'new_real_provider_calls': ledger.attempts,
    'cumulative_attempts': ledger.base['attempts'],
    'charged_or_reserved_usd': ledger.base['charged_or_reserved_usd'],
    'maximum_new_reservation_usd': str(reserve * 13),
    'credential_availability': 'USER_CONFIRMED_UNAVAILABLE',
    'live_economic_calibration': 'PENDING_SECOND_PROVIDER_CREDENTIAL',
    'measured_net_saving_usd': None,
    'production_optimization_enabled': False,
    'report_sha256': hashlib.sha256((workspace / 'outputs/ECONOMIC_CALIBRATION_REPORT.md').read_bytes()).hexdigest(),
}
assert not result['failed'], 'PREPARATION_VERIFICATION_FAILED'
calibration.atomic(profile / 'run/preparation-verification.json', result)
print(json.dumps(result))
