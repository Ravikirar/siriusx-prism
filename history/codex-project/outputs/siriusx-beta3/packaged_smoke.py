"""Offline installed-wheel startup, arbitrary request, shutdown and rollback."""
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from uuid import uuid4

import httpx
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
RELEASE = ROOT / 'outputs/releases/v0.1.0-beta.3'
INSTALLED = RELEASE / 'installed'
STATE = RELEASE / 'smoke-state'
sys.path.insert(0, str(INSTALLED))
CRYPTO = ROOT / 'work/beta2-crypto-deps'
sys.path.insert(1, str(CRYPTO))
os.environ['SIRIUSX_PARENT_LEDGER_PATH'] = str(ROOT / 'outputs/STAGING_BUDGET_LEDGER.json')

from siriusx_beta3.adapter import native  # noqa: E402
from siriusx_beta3.app import create_app  # noqa: E402
from siriusx_beta3.service import OwnerService  # noqa: E402


class FakeProvider:
    def __init__(self):
        self.outbound = []

    async def count(self, body, _key):
        return max(1, len(json.dumps(body, ensure_ascii=False).encode()) // 4)

    async def generate(self, body, _key, _stream):
        self.outbound.append(body)
        count = await self.count(body, _key)
        return ('installed owner answer', {'promptTokenCount': count,
            'cachedContentTokenCount': None, 'candidatesTokenCount': 2,
            'thoughtsTokenCount': None, 'totalTokenCount': count + 2},
            'gemini-3.8-flash', None, 10.0)

    async def close(self):
        pass


def in_process():
    owner = str(uuid4())
    token = 'B' * 48
    state = STATE / owner
    provider = FakeProvider()
    service = OwnerService(state, owner_client_id=owner, provider=provider, provider_key='offline-test-key')
    service.auth.enroll(owner, token, ['SYN-02'])
    headers = {'Authorization': f'Bearer {owner}.{token}'}
    body = {'model': 'gemini-3.8-flash', 'messages': [{'role': 'user', 'content': 'Owner arbitrary question नमस्ते'}]}
    with TestClient(create_app(service)) as client:
        assert client.get('/health/ready').json()['live_approved'] is False
        assert client.get('/').status_code == 200
        assert client.post('/v1/chat/completions', headers=headers, json=body).status_code == 403
        assert not provider.outbound
        service.controls.set(live_approved=True)
        response = client.post('/v1/chat/completions', headers=headers, json=body)
        assert response.status_code == 200
        assert response.json()['strategy'] == 'NO_OP'
        assert provider.outbound[-1] == native(body)
        assert client.get('/beta/metadata', headers=headers).status_code == 200
        service.controls.set(optimization_enabled=False)
        second = client.post('/v1/chat/completions', headers=headers, json=body)
        assert second.status_code == 200 and second.json()['strategy'] == 'NO_OP'
        service.controls.set(shutdown=True)
        assert client.post('/v1/chat/completions', headers=headers, json=body).status_code == 503
    assert not service._provider_key
    return owner


def socket_startup(owner):
    state = STATE / 'socket'
    env = os.environ.copy()
    env['PYTHONPATH'] = os.pathsep.join((str(INSTALLED), str(CRYPTO)))
    command = [sys.executable, '-m', 'siriusx_beta3.cli', '--state', str(state),
               '--owner-client-id', owner, '--port', '8192']
    process = subprocess.Popen(command, cwd=RELEASE, env=env, stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL)
    try:
        ready = False
        for _ in range(100):
            if process.poll() is not None:
                break
            try:
                response = httpx.get('http://127.0.0.1:8192/health/ready', timeout=.2)
                if response.status_code == 200 and response.json()['live_approved'] is False:
                    ready = True
                    break
            except httpx.HTTPError:
                pass
            time.sleep(.1)
        assert ready, 'PACKAGED_LOCAL_STARTUP_FAILED'
    finally:
        process.terminate()
        process.wait(timeout=10)
    try:
        httpx.get('http://127.0.0.1:8192/health/ready', timeout=.5)
    except httpx.HTTPError:
        return
    raise AssertionError('PACKAGED_SHUTDOWN_FAILED')


if __name__ == '__main__':
    owner_id = in_process()
    socket_startup(owner_id)
    print('PACKAGED_SMOKE_PASS')
