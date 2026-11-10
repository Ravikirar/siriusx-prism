"""One packaged Beta.6 owner POST; prompt and key enter only process memory."""
import getpass
import hashlib
import json
import logging
import os
import secrets
import sys
from pathlib import Path
from time import perf_counter
from uuid import uuid4

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'outputs'
RELEASE = OUT / 'releases/v0.1.0-beta.6'
STATE = OUT / 'stage9-owner-live-beta5/state'
RESULT = OUT / 'stage9-owner-live-beta5/BETA6_ONE_CALL_RESULT.json'
os.environ['SIRIUSX_PARENT_LEDGER_PATH'] = str(OUT / 'STAGING_BUDGET_LEDGER.json')
logging.disable(logging.CRITICAL)


def main():
    if RESULT.exists():
        raise SystemExit('BETA6_ONE_CALL_ALREADY_RECORDED')
    identity = json.loads((RELEASE / 'RELEASE_IDENTITY.json').read_text())
    wheel = RELEASE / 'dist/siriusx_prism_beta6_overlay-0.1.0b6-py3-none-any.whl'
    if (identity['version'] != '0.1.0-beta.6' or
            hashlib.sha256(wheel.read_bytes()).hexdigest() != identity['wheel_sha256']):
        raise SystemExit('BETA6_RELEASE_IDENTITY_INVALID')
    sys.path.insert(0, str(RELEASE / 'installed-release'))
    import siriusx_beta6
    from siriusx_beta6.adapter import outbound
    from siriusx_beta6.app import create_app
    from siriusx_beta6.provider import InceptionProvider
    from siriusx_beta6.service import InceptionOwnerService

    if not Path(siriusx_beta6.__file__).resolve().is_relative_to(RELEASE / 'installed-release'):
        raise SystemExit('BETA6_PACKAGED_ROUTE_NOT_LOADED')

    class OneShotProvider:
        def __init__(self):
            self.inner = InceptionProvider()
            self.calls = 0
            self.body_parity = False

        async def close(self):
            await self.inner.close()

        async def generate(self, body, credential):
            self.body_parity = body == outbound(request_body)
            if not self.body_parity or self.calls:
                raise RuntimeError('ONE_CALL_GATE_BLOCKED')
            self.calls += 1
            return await self.inner.generate(body, credential)

    class NoWorker:
        def ready(self):
            return False

        def close(self):
            pass

    # Both inputs are hidden and never written to files, process args, or env.
    prompt = getpass.getpass('One normal owner prompt (hidden): ')
    key = getpass.getpass('Inception owner key (hidden): ').strip()
    if not prompt or len(prompt) > 2000 or not key or len(key) > 256:
        raise SystemExit('BETA6_INPUT_INVALID_NO_PROVIDER_CALL')
    request_body = {'model': 'mercury-2.5', 'messages': [{'role': 'user', 'content': prompt}],
                    'temperature': 0.5, 'max_completion_tokens': 128, 'stream': False}
    client, token = str(uuid4()), secrets.token_urlsafe(48)
    provider = OneShotProvider()
    service = InceptionOwnerService(STATE, client_ids=(client,), provider=provider,
        supervisor=NoWorker(), provider_key=key)
    before = service.ledger.snapshot()
    service.controls.check()
    service.parent_ledger.check()
    service.auth.enroll(client, token, ['SYN-02'])
    service.controls.set(live_approved=True)
    response = None
    completion = None
    failure = None
    started = perf_counter()
    try:
        with TestClient(create_app(service)) as app:
            response = app.post('/v1/chat/completions', json=request_body,
                headers={'Authorization': f'Bearer {client}.{token}'})
            if response.status_code == 200:
                completion = response.json()['choices'][0]['message']['content']
    except Exception:  # noqa: BLE001 - fixed metadata only; no traceback
        failure = 'GATEWAY_EXCEPTION'
    finally:
        service.controls.set(live_approved=False)
        service.auth.revoke(client)
    elapsed = (perf_counter() - started) * 1000
    rows = [row for row in service.journal.records() if row['client_id'] == client]
    events = [row for row in service.ops_journal.records() if row['client_id'] == client]
    after = service.ledger.snapshot()
    stored = bytearray()
    for path in STATE.glob('*'):
        if path.is_file():
            stored.extend(path.read_bytes())
    leaks = any(item and item.encode('utf-8') in stored
                for item in (prompt, key, token, completion))
    row = rows[0] if len(rows) == 1 else None
    event = events[-1] if events else None
    result = {'version': '0.1.0-beta.6', 'provider': 'INCEPTION', 'model': 'mercury-2.5',
        'gateway_http_status': response.status_code if response is not None else None,
        'local_failure': failure,
        'provider_generations': provider.calls, 'retries': 0,
        'provider_stage': provider.inner.last_stage,
        'strategy': row['strategy'] if row else None,
        'reason': row['reason_code'] if row else event['reason_code'] if event else None,
        'original_tokens': row['original_tokens'] if row and row['token_count_source'] == 'PROVIDER_USAGE' else None,
        'forwarded_tokens': row['forwarded_tokens'] if row and row['token_count_source'] == 'PROVIDER_USAGE' else None,
        'cache_state': row['cache_state'] if row else None,
        'optimization_latency_ms': row['optimization_ms'] if row else None,
        'provider_latency_ms': row['provider_ms'] if row else None,
        'total_latency_ms': round(elapsed, 1),
        'provider_cost_usd': None,
        'estimated_saving_usd': row['gross_saving_usd'] if row else None,
        'quality': row['quality'] if row else None,
        'body_parity': 'PASS' if provider.body_parity else 'UNVERIFIED',
        'privacy': 'PASS' if service.controls.read()['privacy_allowed'] else 'FAIL',
        'telemetry_secret_scan': 'PASS' if not leaks else 'FAIL',
        'spend_before': before, 'spend_after': after,
        'paid_billing': 'DISABLED'}
    RESULT.write_text(json.dumps(result, indent=2, sort_keys=True) + '\n', encoding='utf-8')
    print(json.dumps(result, sort_keys=True))
    return 0 if response is not None and response.status_code == 200 and provider.calls == 1 and not leaks else 1


if __name__ == '__main__':
    raise SystemExit(main())
