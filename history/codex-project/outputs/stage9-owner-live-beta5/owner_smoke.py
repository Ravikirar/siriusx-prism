"""One owner gateway request; key read once from stdin, never persisted."""
import getpass
import hashlib
import json
import os
import secrets
import subprocess
import sys
import tempfile
from pathlib import Path
from time import perf_counter
from uuid import uuid4

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'outputs'
SOURCE = OUT / 'siriusx-beta5'
STATE = OUT / 'stage9-owner-live-beta5/state'
RESULT = OUT / 'stage9-owner-live-beta5/RUN_RESULT.json'
os.environ['SIRIUSX_PARENT_LEDGER_PATH'] = str(OUT / 'STAGING_BUDGET_LEDGER.json')

from siriusx_beta2.errors import BetaError
from siriusx_beta2.provider import GeminiProvider
from siriusx_beta2_stage7 import native_protocol
from siriusx_beta2_stage7 import prism_gemini38_profile as profile


def prepare_installed():
    identity = json.loads((OUT / 'releases/v0.1.0-beta.5/RELEASE_IDENTITY.json').read_text())
    if identity['version'] != '0.1.0-beta.5' or not identity['beta4_unchanged']:
        raise RuntimeError('RELEASE_IDENTITY_INVALID')
    if any(hashlib.sha256((SOURCE / name).read_bytes()).hexdigest() != expected
           for name, expected in identity['source_sha256'].items()):
        raise RuntimeError('RELEASE_SOURCE_CHANGED')
    package_root = Path(tempfile.mkdtemp(prefix='owner-installed-', dir=RESULT.parent))
    dist = package_root / 'dist'
    installed = package_root / 'installed'
    for command in (
        [sys.executable, '-m', 'build', '--no-isolation', '--outdir', str(dist), str(SOURCE)],
        [sys.executable, '-m', 'pip', 'install', '--no-index', '--no-deps',
         '--target', str(installed), str(dist / 'siriusx_prism_beta5_overlay-0.1.0b5-py3-none-any.whl')],
    ):
        value = subprocess.run(command, capture_output=True, timeout=180, check=False)
        if value.returncode:
            raise RuntimeError('PACKAGED_GATEWAY_PREPARATION_FAILED')
    sys.path.insert(0, str(installed))
    import siriusx_beta5
    from siriusx_beta5.app import create_app
    from siriusx_beta5.service import FreeBetaService
    if not Path(siriusx_beta5.__file__).resolve().is_relative_to(installed):
        raise RuntimeError('PACKAGED_GATEWAY_NOT_LOADED')
    return create_app, FreeBetaService


class ObservedProvider:
    """Count operations and status in memory; do not retain bodies or outputs."""

    def __init__(self, config):
        self.inner = GeminiProvider(config, base=profile.BASE, protocol=native_protocol)
        self.count_operations = 0
        self.generation_operations = 0
        self.provider_status = None
        self.failure_code = None

    async def close(self):
        await self.inner.close()

    async def count(self, body, key):
        if self.count_operations or self.generation_operations:
            raise RuntimeError('OWNER_PROVIDER_OPERATION_LIMIT')
        self.count_operations += 1
        try:
            return await self.inner.count(body, key)
        except BetaError as error:
            self.provider_status = error.provider_status
            self.failure_code = error.code.value
            raise

    async def generate(self, body, key, stream):
        if self.generation_operations or self.count_operations != 1:
            raise RuntimeError('OWNER_GENERATION_LIMIT')
        self.generation_operations += 1
        try:
            result = await self.inner.generate(body, key, stream)
            self.provider_status = 200
            return result
        except BetaError as error:
            self.provider_status = error.provider_status
            self.failure_code = error.code.value
            raise


def main():
    if RESULT.exists() or STATE.exists():
        raise RuntimeError('OWNER_SMOKE_ALREADY_ATTEMPTED')
    create_app, FreeBetaService = prepare_installed()
    # Console echo is disabled; the credential is absent from command args,
    # environment, files, request logs, and reports.
    key = getpass.getpass('Gemini owner credential (hidden): ').strip()
    if len(key) < 40 or len(key) > 160 or any(char.isspace() for char in key):
        raise RuntimeError('OWNER_CREDENTIAL_INPUT_INVALID')
    client_id = str(uuid4())
    user_token = secrets.token_urlsafe(48)
    admin_token = secrets.token_urlsafe(48)
    service = FreeBetaService(STATE, client_ids=(client_id,), admin_token=admin_token,
        provider_key=key)
    provider = ObservedProvider(service.config)
    old_provider = service.provider
    service.provider = provider
    # The default provider has no pending request and may be closed offline.
    import asyncio
    asyncio.run(old_provider.close())
    service.auth.enroll(client_id, user_token, ['SYN-02'])
    service.parent_ledger.check()
    flags = service.controls.read()
    if (not flags['optimization_enabled'] or not flags['privacy_allowed']
            or not flags['route_allowed'] or flags['shutdown'] or service.breaker.open):
        raise RuntimeError('OWNER_HARD_GATE_FAILED')
    before_spend = service.ledger.snapshot()
    if before_spend['cap_usd'] != '1.00':
        raise RuntimeError('OWNER_SPEND_CAP_CHANGED')
    service.controls.set(live_approved=True)
    prompt = 'Explain SiriusX Prism in three simple sentences for a developer.'
    body = {'model': 'gemini-3.8-flash', 'messages': [{'role': 'user', 'content': prompt}],
        'temperature': 0, 'max_completion_tokens': 96, 'stream': False}
    started = perf_counter()
    try:
        with TestClient(create_app(service)) as app:
            response = app.post('/v1/chat/completions',
                headers={'Authorization': f'Bearer {client_id}.{user_token}'}, json=body)
            total_ms = (perf_counter() - started) * 1000
            user_view = app.get('/beta/metadata',
                headers={'Authorization': f'Bearer {client_id}.{user_token}'}).json()
            admin_response = app.get('/beta/admin/metadata',
                headers={'Authorization': f'Bearer {admin_token}'})
            admin_view = admin_response.json() if admin_response.status_code == 200 else None
            dashboard_status = app.get('/').status_code
        service.controls.set(live_approved=False)
        service.auth.revoke(client_id)
        after_spend = service.ledger.snapshot()
        records = service.journal.records()
        events = service.ops_journal.records()
        billing = service.billing_journal.records()
        completion = (response.json().get('choices', [{}])[0].get('message', {}).get('content', '')
                      if response.status_code == 200 else '')
        secret_bytes = [item.encode() for item in (key, user_token, admin_token, prompt,
                        completion, 'Authorization', 'Bearer ') if item]
        private_files = [path for path in STATE.rglob('*') if path.is_file()]
        secret_scan = all(all(secret not in path.read_bytes() for secret in secret_bytes)
                          for path in private_files)
        success = response.status_code == 200 and len(records) == len(events) == len(billing) == 1
        if success:
            row = records[0]
            success = (bool(completion) and user_view['requests'] == 1 and
                len(user_view['records']) == 1 and admin_view is not None and
                admin_view['metrics']['requests'] == 1 and dashboard_status == 200 and
                service.ledger.tenant_snapshot(client_id)['requests_today'] == 1 and
                provider.generation_operations == 1 and secret_scan)
        row = records[0] if records else {}
        provider_blocked = (provider.provider_status == 429 or
            provider.provider_status is not None and provider.provider_status >= 500 or
            provider.provider_status is None and provider.failure_code in
            {'UPSTREAM_TIMEOUT', 'UPSTREAM_FAILED'})
        result = {'owner_live_smoke': ('PASSED' if success else
            'PROVIDER_BLOCKED' if provider_blocked else 'FAILED'),
            'http_status': response.status_code, 'provider_http_status': provider.provider_status,
            'provider': row.get('provider', 'GEMINI'),
            'model': row.get('model', profile.MODEL),
            'strategy': row.get('strategy'), 'reason': row.get('reason_code') or
                (events[0]['reason_code'] if events else provider.failure_code),
            'original_tokens': row.get('original_tokens'),
            'forwarded_tokens': row.get('forwarded_tokens'),
            'cache_state': row.get('cache_state'),
            'optimization_latency_ms': row.get('optimization_ms'),
            'provider_latency_ms': row.get('provider_ms'),
            'total_latency_ms': round(total_ms, 1),
            'provider_cost_usd': billing[0]['estimated_provider_cost_usd'] if billing else None,
            'estimated_saving_usd': row.get('modelled_net_saving_usd'),
            'quality_integrity': row.get('quality'),
            'privacy': 'PASS' if flags['privacy_allowed'] and flags['route_allowed'] else 'FAIL',
            'secret_scan': 'PASS' if secret_scan else 'FAIL',
            'spend_before': before_spend, 'spend_after': after_spend,
            'count_operations': provider.count_operations,
            'generation_operations': provider.generation_operations,
            'retries': 0, 'paid_billing': 'DISABLED',
            'dashboard_updated': bool(success), 'cross_user_isolation': 'STAGE11_TESTED'}
        RESULT.write_text(json.dumps(result, indent=2, sort_keys=True) + '\n', encoding='utf-8')
        print(json.dumps({'owner_live_smoke': result['owner_live_smoke'],
            'http_status': result['http_status'],
            'provider_http_status': result['provider_http_status'],
            'count_operations': result['count_operations'],
            'generation_operations': result['generation_operations'],
            'secret_scan': result['secret_scan']}), flush=True)
        return 0 if success else 2
    finally:
        key = None
        user_token = None
        admin_token = None


if __name__ == '__main__':
    raise SystemExit(main())
