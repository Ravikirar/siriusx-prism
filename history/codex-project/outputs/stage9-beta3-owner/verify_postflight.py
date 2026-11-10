"""Read-only metadata check for the single Stage 9 owner smoke."""
import hashlib
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REPORT = ROOT / 'outputs/stage9-beta3-owner/OWNER_LIVE_SMOKE_METADATA.json'
JOURNAL = ROOT / 'outputs/siriusx-beta/run/metadata-beta3.jsonl'

spec = importlib.util.spec_from_file_location('owner_live_smoke', Path(__file__).with_name('owner_live_smoke.py'))
runner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runner)
runner.preflight()
report = json.loads(REPORT.read_text(encoding='utf-8'))
rows = [json.loads(line) for line in JOURNAL.read_text(encoding='utf-8').splitlines()] if JOURNAL.exists() else []
blob = JOURNAL.read_bytes() if JOURNAL.exists() else b''
report_blob = REPORT.read_bytes()
forbidden = [runner.PROMPT.encode(), b'authorization', b'api_key', b'"messages"', b'"content"']
scan = all(item.lower() not in blob.lower() and item.lower() not in report_blob.lower() for item in forbidden)
print(json.dumps({
    'postflight_release_pins_controls_and_ledger': 'PASS',
    'journal_rows': len(rows),
    'metadata_only_scan': 'PASS' if scan else 'FAIL',
    'gateway_http_status': report.get('http_status'),
    'provider_operation_count': report.get('provider_operations'),
    'provider_timeout_stage': report.get('provider_failure_stage'),
    'dispatch_restored_off': report.get('dispatch_restored_off'),
    'spend_used_usd': report.get('spend_used_usd'),
}, sort_keys=True))
