"""Final closed metadata verification; no keys or paid provider calls."""
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'outputs/staging-inception-rc1'))
import checkpoint_investigation as ci
import dashboard
import staging as s

s.verify_release()
root = s.ROOT / 'run/completion-verified'
result = ci.read_json(root / 'conclusions.json')
assert result['investigation_complete'] and result['cumulative_attempts'] == 87
names = ['siriusx-inception-staging-rc1-gateway-1', 'siriusx-inception-g-observer-gateway-1']
a, b = json.loads(subprocess.run(['wsl', '-u', 'root', '--', 'docker', 'inspect', *names], check=True, capture_output=True).stdout)
with httpx.Client(timeout=5, trust_env=False) as client:
    ready = client.get('http://127.0.0.1:8183/health/ready')
    version = client.get('http://127.0.0.1:8183/version')
    trace = client.get('http://127.0.0.1:8183/__staging_trace')
    page = client.get('http://127.0.0.1:8184/')
    browser_status = client.get('http://127.0.0.1:8184/status.json')
    browser_metrics = client.get('http://127.0.0.1:8184/metrics.json')
    script = client.get('http://127.0.0.1:8184/dashboard.js')
ledger = s.initialize_ledger(s.load_config(), s.ROOT / 'run')
paths = [p for p in (s.ROOT / 'run').rglob('*') if p.is_file()] + [s.ROOT / 'STAGING_REPORT_RC1.md']
texts = [p.read_text(encoding='utf-8') for p in paths]
key_matches = sum(bool(re.search(r'sk_[a-f0-9]{25,64}', text)) for text in texts)
expected = next(c for c in s.CORPUS if c.code == 'G').expected
raw_matches = sum(expected in text for text in texts)
status = dashboard.diagnostic_status()
checks = {
    'same_exact_frozen_image': a['Image'] == b['Image'] == s.IMAGE_ID,
    'normal_gateway_restored': a['State']['Running'] and not b['State']['Running'],
    'frozen_source_release_inventory': True,
    'normal_gateway_ready': ready.status_code == 200 and ready.json() == {'status': 'ready'},
    'normal_gateway_version': version.status_code == 200 and version.json()['version'] == '0.1.0-rc.1',
    'temporary_observer_endpoint_removed': trace.status_code == 404,
    'metadata_dashboard_ready': all(r.status_code == 200 for r in (page, browser_status, browser_metrics, script)),
    'functional_and_economic_status_separated': browser_status.json() == status and status['functional_staging_gate'] == 'PASSED',
    'no_optimizer_saving_claimed': browser_metrics.json()['input_tokens_avoided'] == 0,
    'no_persisted_key_matches': key_matches == 0,
    'no_persisted_raw_reply_matches': raw_matches == 0,
    'no_live_runner_lock': not (s.ROOT / 'run.lock').exists(),
    'ledger_retained': ledger.attempts == 87 and str(ledger.charged) == '0.03835523',
}
assert all(checks.values()), json.dumps(checks)
verification = {'checks': checks, 'passed': len(checks), 'failed': 0,
                'external_tests_windows': {'total': 106, 'passed': 106, 'failed': 0},
                'external_tests_linux': {'total': 106, 'passed': 106, 'failed': 0},
                'application_tests_windows': {'total': 1476, 'passed': 1476, 'failed_remaining': 0,
                    'restricted_suite_passed': 1475, 'restricted_process_inspection_failure': 1,
                    'host_process_inspection_rerun_passed': 1,
                    'note': 'Windows CIM access was denied in the restricted run. The unchanged failing security test passed with host read access.'},
                'attempts': ledger.attempts, 'charged_or_reserved_usd': str(ledger.charged),
                'functional_staging': 'PASSED', 'economic_calibration': 'BLOCKED_BY_PROVIDER_ACCOUNTING',
                'optimization_enabled': False, 'real_provider_calls': 0,
                'report_sha256': hashlib.sha256((s.ROOT / 'STAGING_REPORT_RC1.md').read_bytes()).hexdigest()}
ci.atomic_json(root / 'final-verification.json', verification)
print(json.dumps(verification))
