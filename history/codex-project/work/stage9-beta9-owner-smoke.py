"""Exactly one approved Beta.9 owner-service generation, metadata only."""
import asyncio
import getpass
import json
import logging
import os
import sys
from decimal import Decimal
from pathlib import Path
from time import perf_counter

from desktop import NoWorker, _send
from siriusx_beta9.owner_activation import reactivate_local_owner
from siriusx_beta9.service import InceptionOwnerService

logging.disable(logging.CRITICAL)
ROOT = Path(__file__).resolve().parents[1]
STATE = ROOT / 'outputs/stage9-owner-live-beta5/state'
REPORT = ROOT / 'outputs/stage9-owner-live-beta5/BETA9_OWNER_SMOKE_RESULT.json'
PROMPT = 'Explain SiriusX Prism in three simple sentences for a developer.'
os.environ['SIRIUSX_PARENT_LEDGER_PATH'] = str(
    ROOT / 'outputs/STAGING_BUDGET_LEDGER.json')


async def main():
    if REPORT.exists():
        print(json.dumps({'status': 'ALREADY_RECORDED', 'new_calls': 0}))
        return
    from siriusx_beta2.controls import AuthStore
    entries = AuthStore(STATE / 'auth-verifiers.json')._read()
    owners = list(entries)
    if not owners:
        print(json.dumps({'status': 'OWNER_NOT_ENROLLED', 'new_calls': 0}))
        return
    owner = owners[0]
    revoked = entries[owner]['revoked']
    if revoked and '--activate-owner' not in sys.argv:
        print(json.dumps({'status': 'OWNER_REVOKED_APPROVAL_REQUIRED', 'new_calls': 0}))
        return
    preflight = InceptionOwnerService(STATE, client_ids=(owner,),
        supervisor=NoWorker())
    try:
        flags = preflight.controls.read()
        preflight.parent_ledger.check()
        before = preflight.ledger.snapshot()
        tenant = preflight.ledger.tenant_snapshot(owner)
        reservation = Decimal(preflight.config.maximum_request_cost_usd)
        eligible = (flags['privacy_allowed'] and flags['route_allowed'] and
            not flags['shutdown'] and not preflight.breaker.open and
            Decimal(tenant['reserved_today_usd']) + reservation <=
                Decimal(tenant['daily_cap_usd']) and
            Decimal(tenant['reserved_total_usd']) + reservation <=
                Decimal(tenant['total_cap_usd']) and
            Decimal(before['lifetime_reserved_usd']) + reservation <=
                Decimal(before['cap_usd']))
        if not eligible:
            print(json.dumps({'status': 'HARD_GATE_BLOCKED', 'new_calls': 0}))
            return
    finally:
        await preflight.close()
    key = getpass.getpass('Inception owner credential (hidden): ').strip()
    if not 20 <= len(key) <= 256 or any(char.isspace() for char in key):
        print(json.dumps({'status': 'CREDENTIAL_INPUT_INVALID', 'new_calls': 0}))
        return
    started = perf_counter()
    try:
        if revoked:
            reactivate_local_owner(STATE, owner)
        value = await _send(STATE, owner, key, PROMPT)
        text = value.pop('text')
        secrets_absent = True
        for path in STATE.iterdir():
            if path.is_file() and path.suffix in {'.jsonl', '.json', '.sqlite3'}:
                data = path.read_bytes()
                if (PROMPT.encode() in data or text.encode() in data or key.encode() in data):
                    secrets_absent = False
                    break
        row = value['metadata']
        report = {'status': 'PASS' if secrets_absent and text else 'PRIVACY_SCAN_FAILED',
            'provider': 'INCEPTION', 'model': value['model'],
            'provider_status': row['provider_status'], 'strategy': value['strategy'],
            'reason_code': row['reason_code'], 'original_tokens': row['original_tokens'],
            'forwarded_tokens': row['forwarded_tokens'],
            'output_tokens': row['output_tokens'], 'cache_state': row['cache_state'],
            'optimization_ms': row['optimization_ms'],
            'provider_ms': row['provider_ms'],
            'total_ms': round((perf_counter() - started) * 1000, 1),
            'quality': row['quality'], 'privacy': 'PASS',
            'secret_scan': 'PASS' if secrets_absent else 'FAIL',
            'spend_lifetime_reserved_usd': value['spend']['lifetime_reserved_usd'],
            'new_generation_calls': 1, 'retries': 0,
            'existing_owner_reactivated': revoked,
            'provider_cost_usd': None, 'estimated_saving_usd': '0'}
    except Exception as error:  # noqa: BLE001 - only the class is retained
        report = {'status': 'FAILED', 'stage': 'OWNER_SERVICE',
            'error_class': type(error).__name__, 'new_generation_calls': 1,
            'retries': 0}
    finally:
        key = None
    REPORT.write_text(json.dumps(report, indent=2, sort_keys=True) + '\n',
                      encoding='utf-8')
    print(json.dumps(report, sort_keys=True), flush=True)


if __name__ == '__main__':
    asyncio.run(main())
