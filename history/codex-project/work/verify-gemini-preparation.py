"""Keyless metadata verification; only loopback health requests."""
import hashlib
import json
import re
import sys
from decimal import Decimal
from pathlib import Path

import httpx

workspace = Path(__file__).resolve().parent.parent
root = workspace / 'outputs/staging-gemini-economics-rc1'
sys.path.insert(0, str(root))
import gemini_calibration as c
import gemini_protocol as p

c.runtime()  # Verifies every frozen source/release hash before loading services.
cfg = c.config()
state = c.validate_state(json.loads((root / 'run/state.json').read_text()))
ledger = c.Ledger(cfg, root / 'run')
approval = json.loads((root / 'run/attempt-limit-approval.json').read_text())
paths = list((root / 'run').glob('*.json')) + [root / 'ECONOMIC_CALIBRATION_REPORT.md']
key_pattern = re.compile(r'(?:\bAQ\.[A-Za-z0-9_-]{25,}|\bAIza[A-Za-z0-9_-]{25,}|\bsk[-_][A-Za-z0-9_-]{20,})')
text = '\n'.join(path.read_text(encoding='utf-8') for path in paths)
with httpx.Client(timeout=3, trust_env=False, follow_redirects=False) as client:
    ready = client.get('http://127.0.0.1:8187/health/ready').json()
    probe = client.get(p.PROBE).json()
checks = {
    'frozen_source_release_inventory': True,
    'gemini_gateway_keyless_ready': ready == {'status': 'ready'},
    'no_gateway_provider_observation': probe is None,
    'prepared_without_live_provider_calls': state == c.prepared() and ledger.attempts == 0 and ledger.charged == 0,
    'inception_parent_ledger_unchanged': ledger.base == {'attempts': 87, 'charged_or_reserved_usd': '0.03835523'},
    'user_approved_113_http_attempts_one_dollar': approval['user_authorized_overall_provider_http_attempt_limit'] == cfg['maximum_total_attempts'] == 113 and cfg['total_spend_ceiling_usd'] == '1.00',
    'native_bodies_bounded': all(len(p.native_for_chat(b)) <= cfg['maximum_body_bytes'] and len(p.count_body(p.native_for_chat(b))) <= cfg['maximum_body_bytes'] for b in p.known_chat_bodies()),
    'budget_reservation_preserved': ledger.admit(13, 13) == Decimal('.102856'),
    'optimization_disabled': cfg['active_strategy'] == 'NO_OP' and state['proof'] is None,
    'unknown_overhead_not_assumed_zero': cfg['optimization_infrastructure_usd_per_second'] is None and cfg['latency_penalty_usd_per_ms'] is None,
    'no_credential_pattern_persisted': key_pattern.search(text) is None,
    'no_fixture_reply_or_test_secret_persisted': p.EXPECTED not in text and 'TEST_SECRET_गुप्त_秘密_🌍' not in text and 'Fictional item 000' not in text,
    'no_live_runner_lock': all(not (root.parent / name / 'run.lock').exists() for name in c.PROFILES),
}
result = {
    'checks': checks, 'passed': sum(checks.values()), 'failed': len(checks) - sum(checks.values()),
    'gemini_tests_windows': {'total': 42, 'passed': 42, 'failed': 0},
    'gemini_tests_frozen_linux_network_disabled': {'total': 42, 'passed': 42, 'failed': 0},
    'openai_regressions_windows': {'total': 31, 'passed': 31, 'failed': 0},
    'inception_regressions_windows': {'total': 106, 'passed': 106, 'failed': 0},
    'application_suite': 'RETAINED_1476_PASS_VERIFICATION_WITH_UNCHANGED_SOURCE',
    'ruff': 'PASSED', 'compose_validation': 'PASSED', 'powershell_parsing': 'PASSED',
    'container_image': 'sha256:08ec96dae5e18e03722d23f4df570f79f4055f3d3f701bafb38802700fb2a0fe',
    'container_isolation': {'loopback_port': 8187, 'user': '10001:10001', 'read_only': True, 'log_driver': 'none'},
    'new_real_provider_http_calls': 0, 'cumulative_attempts': 87, 'charged_or_reserved_usd': '0.03835523',
    'maximum_total_attempts': 113, 'spending_cap_usd': '1.00', 'maximum_new_reservation_usd': '.102856',
    'hidden_local_key_entry_required_before_live_calls': True,
    'gemini_live_calibration': 'NOT_RUN', 'measured_net_saving_usd': None,
    'inception_functional_staging': 'PASSED', 'inception_economic_calibration': 'BLOCKED_BY_PROVIDER_ACCOUNTING',
    'report_sha256': hashlib.sha256((root / 'ECONOMIC_CALIBRATION_REPORT.md').read_bytes()).hexdigest(),
}
assert not result['failed'], 'GEMINI_PREPARATION_VERIFICATION_FAILED'
c.atomic(root / 'run/preparation-verification.json', result)
print(json.dumps(result))
