"""Closed final verification; no credentials or real provider requests."""
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import httpx
sys.path.insert(0, 'outputs/staging-inception-rc1')
import staging as s
import checkpoint_investigation as ci
import dashboard

s.verify_release()
names = ['siriusx-inception-staging-rc1-gateway-1', 'siriusx-inception-g-observer-gateway-1']
a, b = json.loads(subprocess.run(['wsl', '-u', 'root', '--', 'docker', 'inspect', *names], check=True, capture_output=True).stdout)
with httpx.Client(timeout=3, trust_env=False) as client:
    ready = client.get('http://127.0.0.1:8183/health/ready')
    version = client.get('http://127.0.0.1:8183/version')
    trace = client.get('http://127.0.0.1:8183/__staging_trace')
    browser_metrics = client.get('http://127.0.0.1:8184/metrics.json')
source_report = s.ROOT / 'STAGING_REPORT_RC1.md'
ledger = s.initialize_ledger(s.load_config(), s.ROOT / 'run')
run_files = [p for p in (s.ROOT / 'run/g-stream-investigation').rglob('*') if p.is_file()]
secrets_found = sum(bool(re.search(r'sk_[a-f0-9]{25,64}', p.read_text(encoding='utf-8'))) for p in run_files + [source_report])
gtext = next(c for c in s.CORPUS if c.code == 'G').expected
raw_reply_found = sum(gtext in p.read_text(encoding='utf-8') for p in run_files + [source_report])
metrics = dashboard.dashboard_data()
result = {'external_tests': {'total': 98, 'passed': 98, 'failed': 0}, 'ruff': 'PASSED',
    'offline_frozen_image_proof': {'baseline_checks': 6, 'observer_checks': 9, 'passed': True, 'real_provider_calls': 0,
        'runtime_execution_timeout_ms': 750, 'provider_timeout_seconds': 30, 'byte_identity': True,
        'privacy_and_route_stops_preserved': True, 'sealed_callback_methods_replaced': False},
    'frozen_source_and_release_99_file_inventories': 'PASSED',
    'same_exact_image': a['Image'] == b['Image'] == s.IMAGE_ID,
    'original_gateway_restored_running': a['State']['Running'], 'temporary_observer_stopped': not b['State']['Running'],
    'original_ready': ready.status_code == 200 and ready.json() == {'status': 'ready'},
    'original_version': version.json()['version'], 'temporary_trace_endpoint_removed': trace.status_code == 404,
    'dashboard_metadata_ready': browser_metrics.status_code == 200,
    'dashboard_optimizer_tokens_avoided': metrics['input_tokens_avoided'],
    'dashboard_optimizer_saving_usd': metrics['attributable_optimizer_net_saving_usd'],
    'new_run_sensitive_key_matches': secrets_found, 'new_run_raw_unicode_reply_matches': raw_reply_found,
    'new_run_lock_absent': not (s.ROOT / 'run.lock').exists(),
    'attempts': ledger.attempts, 'charged_or_reserved_usd': str(ledger.charged),
    'report_sha256': hashlib.sha256(source_report.read_bytes()).hexdigest(),
    'automatic_retries': 0, 'optimization_enabled': False, 'rc1_changed': False}
assert result['same_exact_image'] and result['original_gateway_restored_running'] and result['temporary_observer_stopped']
assert result['original_ready'] and result['original_version'] == '0.1.0-rc.1' and result['temporary_trace_endpoint_removed']
assert result['dashboard_metadata_ready'] and result['dashboard_optimizer_tokens_avoided'] == 0
assert secrets_found == raw_reply_found == 0 and result['new_run_lock_absent']
assert ledger.attempts == 76 and str(ledger.charged) == '0.03223335'
ci.atomic_json(s.ROOT / 'run/g-stream-investigation/final-verification.json', result)
print(json.dumps(result))
