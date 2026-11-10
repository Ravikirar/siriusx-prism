"""Offline smoke against wheel-installed gateway packages, never source imports."""
from __future__ import annotations

import asyncio
import json
import os
import shutil
import subprocess
import sys
from dataclasses import asdict, replace
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import httpx

ROOT = Path(__file__).resolve().parents[2] / 'outputs'
GATE = ROOT / 'stage8-release/final-gate-20260929-final'
SMOKE = GATE / 'smoke-release-gate'
KEY = 'TEST_DATA_ONLY_NOT_A_PROVIDER_CREDENTIAL'


def packaged(revision: str) -> None:
    import siriusx_beta2
    import siriusx_optimizer

    root = (GATE / f'installed-{revision}').resolve()
    assert Path(siriusx_beta2.__file__).resolve().is_relative_to(root)
    assert Path(siriusx_optimizer.__file__).resolve().is_relative_to(root)


def state(name: str, cases=('SYN-05',)):
    from siriusx_beta2.config import BetaConfig
    from siriusx_beta2.controls import AuthStore, Controls, SpendLedger, atomic_json

    folder = SMOKE / name
    folder.mkdir(parents=True, exist_ok=True)
    atomic_json(folder / 'beta_config.json', asdict(BetaConfig()))
    controls = Controls(folder / 'controls.json')
    controls.set(live_approved=True, optimization_enabled=True)
    SpendLedger(folder / 'spend.sqlite3', BetaConfig())
    client, token = str(uuid4()), 'A' * 43
    AuthStore(folder / 'auth-verifiers.json').enroll(client, token, cases)
    return folder, controls, {'Authorization': f'Bearer {client}.{token}'}


class Provider:
    def __init__(self, original, transformed, *, before=3248, after=1108,
                 status=None):
        self.original, self.transformed = original, transformed
        self.before, self.after, self.status = before, after, status
        self.calls = []
        self.closed = False

    async def count(self, native, key):
        assert key == KEY
        self.calls.append('COUNT')
        assert native in (self.original, self.transformed)
        return self.before if native == self.original else self.after

    async def generate(self, native, key, stream):
        from siriusx_beta2 import fixtures
        from siriusx_beta2.errors import BetaError, Code

        assert key == KEY
        self.calls.append('GENERATE')
        if self.status is not None:
            raise BetaError(Code.UPSTREAM, 502, provider_status=self.status)
        count = self.before if native == self.original else self.after
        usage = {'promptTokenCount': count, 'cachedContentTokenCount': 0,
                 'candidatesTokenCount': 50, 'thoughtsTokenCount': 0,
                 'totalTokenCount': count + 50}
        return (json.dumps(fixtures.EXPECTED, ensure_ascii=False), usage,
                'gemini-3.8-flash', 4.0, 20.0)

    async def close(self):
        self.closed = True


class Supervisor:
    def __init__(self, *, ready=True, quality='PASS'):
        self.available, self.quality = ready, quality
        self.closed = False

    def ready(self):
        return self.available

    def call(self, spec, value, **kwargs):
        from siriusx_beta2_stage7 import live_worker

        assert (spec.module, spec.function) == (
            'siriusx_beta2_stage7.live_worker', 'transform')
        result = live_worker.transform(value)
        result['quality'] = self.quality
        return SimpleNamespace(success=True, value=result)

    def close(self):
        self.closed = True


async def call(service, headers, *, health=False):
    from siriusx_beta2.app import create_app

    app = create_app(service)
    async with (app.router.lifespan_context(app),
                httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                  base_url='http://local.test') as client):
        ready = await client.get('/health/ready')
        if health:
            return ready, None
        response = await client.post('/v1/chat/completions', headers=headers,
            json={'case': 'SYN-05', 'stream': False})
        return ready, response


async def run_r5() -> dict[str, str]:
    from siriusx_beta2.qualified_service import QualifiedBetaService
    from siriusx_beta2_stage7 import economics_correction
    from siriusx_beta2_stage7.live_policy import LiveReadySupervisor

    original, transformed = QualifiedBetaService._candidate(5)
    results = {}

    folder, _controls, headers = state('eligible')
    provider = Provider(original, transformed)
    worker = LiveReadySupervisor()
    worker.startup(warm_workers=2, timeout_seconds=15)
    service = QualifiedBetaService(folder, provider=provider, supervisor=worker,
                                   provider_key=KEY)
    ready, response = await call(service, headers)
    assert ready.status_code == response.status_code == 200
    assert service.journal.records()[-1]['strategy'] == 'DEDUPLICATE'
    assert provider.calls.count('GENERATE') == 1 and provider.closed
    assert not worker.ready()
    results['health'] = results['eligible_dedupe'] = results['clean_shutdown'] = 'PASS'

    folder, _controls, headers = state('unknown-cache')
    provider = Provider(original, transformed, before=4096)
    service = QualifiedBetaService(folder, provider=provider, supervisor=Supervisor(),
                                   provider_key=KEY)
    _ready, response = await call(service, headers)
    assert response.status_code == 200
    assert service.journal.records()[-1]['strategy'] == 'NO_OP'
    results['unknown_cache_noop'] = 'PASS'

    folder, _controls, headers = state('capacity')
    provider = Provider(original, transformed)
    service = QualifiedBetaService(folder, provider=provider,
                                   supervisor=Supervisor(ready=False), provider_key=KEY)
    _ready, response = await call(service, headers)
    assert response.status_code == 200
    assert service.journal.records()[-1]['strategy'] == 'NO_OP'
    results['unavailable_worker_noop'] = 'PASS'

    folder, _controls, headers = state('economics')
    provider = Provider(original, transformed)
    original_quote = economics_correction.quote
    def expensive_quote(*args, **kwargs):
        kwargs['config'] = replace(economics_correction.LIMITS,
                                   execution_request_fee_usd='0.01')
        result = original_quote(*args, **kwargs)
        assert float(result['modelled_net_usd']) < 0
        return result
    economics_correction.quote = expensive_quote
    try:
        service = QualifiedBetaService(folder, provider=provider,
                                       supervisor=Supervisor(), provider_key=KEY)
        _ready, response = await call(service, headers)
        assert response.status_code == 200
        assert service.journal.records()[-1]['strategy'] == 'NO_OP'
    finally:
        economics_correction.quote = original_quote
    results['negative_economics_noop'] = 'PASS'

    folder, controls, headers = state('privacy')
    controls.set(privacy_allowed=False)
    provider = Provider(original, transformed)
    service = QualifiedBetaService(folder, provider=provider,
                                   supervisor=Supervisor(), provider_key=KEY)
    from siriusx_beta2.app import create_app
    app = create_app(service)
    async with (app.router.lifespan_context(app),
                httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                  base_url='http://local.test') as client):
        response = await client.post('/v1/chat/completions', headers=headers,
            json={'case': 'SYN-05', 'stream': False})
    assert response.status_code == 403 and provider.calls == []
    results['privacy_stop'] = 'PASS'

    folder, _controls, headers = state('integrity')
    provider = Provider(original, transformed)
    service = QualifiedBetaService(folder, provider=provider,
        supervisor=Supervisor(quality='FAIL'), provider_key=KEY)
    _ready, response = await call(service, headers)
    assert response.status_code == 200
    assert service.journal.records()[-1]['fallback_action'] == 'RAW_FORWARD'
    assert service.journal.records()[-1]['strategy'] == 'NO_OP'
    results['integrity_safe_fallback'] = 'PASS'

    folder, _controls, headers = state('provider-503')
    provider = Provider(original, transformed, status=503)
    service = QualifiedBetaService(folder, provider=provider,
                                   supervisor=Supervisor(), provider_key=KEY)
    app = create_app(service)
    async with (app.router.lifespan_context(app),
                httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                  base_url='http://local.test') as client):
        for _ in range(4):
            response = await client.post('/v1/chat/completions', headers=headers,
                json={'case': 'SYN-05', 'stream': False})
            assert response.status_code == 502
    assert provider.calls.count('GENERATE') == 4
    assert service.breaker.open and service.controls.read()['shutdown']
    results['provider_503_circuit'] = 'PASS'

    folder, _controls, headers = state('restart')
    for _ in range(2):
        provider = Provider(original, transformed)
        service = QualifiedBetaService(folder, provider=provider,
                                       supervisor=Supervisor(), provider_key=KEY)
        ready, _ = await call(service, headers, health=True)
        assert ready.status_code == 200 and provider.closed
    results['restart'] = 'PASS'
    return results


async def run_r3() -> dict[str, str]:
    from siriusx_beta2 import fixtures
    from siriusx_beta2.app import BetaService, create_app
    from siriusx_beta2.config import BetaConfig

    folder, controls, headers = state('rollback-r3', ('MEDIUM_25',))
    controls.set(optimization_enabled=False, live_approved=True, shutdown=False)
    class LegacyProvider:
        closed = False
        async def count(self, native, key):
            assert key == KEY
            return 10000
        async def generate(self, native, key, stream):
            assert key == KEY
            usage = {'promptTokenCount': 10000, 'cachedContentTokenCount': 0,
                     'candidatesTokenCount': 50, 'thoughtsTokenCount': 0,
                     'totalTokenCount': 10050}
            return (json.dumps(fixtures.EXPECTED, ensure_ascii=False), usage,
                    BetaConfig().model, 4.0, 20.0)
        async def close(self):
            self.closed = True
    provider = LegacyProvider()
    service = BetaService(folder, BetaConfig(), provider=provider,
                          supervisor=Supervisor(), provider_key=KEY)
    app = create_app(service)
    async with (app.router.lifespan_context(app),
                httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                  base_url='http://local.test') as client):
        health = await client.get('/health/ready')
        response = await client.post('/v1/chat/completions',
            headers=headers,
            json={'case': 'MEDIUM_25', 'stream': False})
    assert health.status_code == response.status_code == 200
    assert service.journal.records()[-1]['strategy'] == 'NO_OP'
    assert provider.closed
    return {'rollback_previous_package_config': 'PASS'}


def main() -> int:
    revision = sys.argv[1]
    assert revision in {'r5', 'r3'}
    if revision == 'r3':
        shutil.copy2(ROOT / 'siriusx-beta2/PARENT_LEDGER_PIN.json',
                     GATE / 'installed-r3/PARENT_LEDGER_PIN.json')
    packaged(revision)
    SMOKE.mkdir(exist_ok=True)
    parent = SMOKE / 'parent-ledger.json'
    if not parent.exists():
        shutil.copy2(ROOT / 'STAGING_BUDGET_LEDGER.json', parent)
    os.environ['SIRIUSX_PARENT_LEDGER_PATH'] = str(parent.resolve())
    results = asyncio.run(run_r5() if revision == 'r5' else run_r3())
    (SMOKE / f'{revision}-smoke.json').write_text(
        json.dumps(results, indent=2, sort_keys=True) + '\n', encoding='utf-8')
    print(json.dumps({'revision': revision, 'checks': len(results), 'failed': 0}))
    if revision == 'r5':
        env = os.environ.copy()
        env['PYTHONPATH'] = str((GATE / 'installed-r3').resolve())
        command = [sys.executable, str(Path(__file__).resolve()), 'r3']
        result = subprocess.run(command, cwd=GATE, env=env,
            capture_output=True, text=True, timeout=60, check=False)
        if result.returncode:
            print('ROLLBACK_SMOKE_FAILED')
            return 1
        print(result.stdout.strip())
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
