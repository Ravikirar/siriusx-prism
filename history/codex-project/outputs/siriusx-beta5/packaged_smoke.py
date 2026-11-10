"""Installed-wheel, two-user private gateway smoke. No provider network."""
import json
import os
import sys
import tempfile
from pathlib import Path
from uuid import uuid4

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
TARGET = Path(sys.argv[1]).resolve()
PROJECT = Path(__file__).resolve().parent
sys.path = [part for part in sys.path if Path(part or '.').resolve() != PROJECT]
sys.path.insert(0, str(TARGET))
os.environ['SIRIUSX_PARENT_LEDGER_PATH'] = str(ROOT / 'outputs/STAGING_BUDGET_LEDGER.json')

import siriusx_beta5
from siriusx_beta5.app import create_app
from siriusx_beta5.service import FreeBetaService


class FakeProvider:
    async def close(self):
        pass

    async def count(self, body, _key):
        return max(1, len(json.dumps(body).encode()) // 4)

    async def generate(self, body, _key, _stream):
        count = max(1, len(json.dumps(body).encode()) // 4)
        return ('offline reply', {'promptTokenCount': count,
            'cachedContentTokenCount': None, 'candidatesTokenCount': 2,
            'thoughtsTokenCount': None, 'totalTokenCount': count + 2},
            'gemini-3.8-flash', None, 4.0)


class NoWorker:
    def ready(self):
        return False

    def close(self):
        pass


def main():
    assert Path(siriusx_beta5.__file__).resolve().is_relative_to(TARGET)
    state = Path(tempfile.mkdtemp(prefix='packaged-free-beta-', dir=TARGET.parent))
    clients = tuple(str(uuid4()) for _ in range(3))
    admin = 'Z' * 48
    service = FreeBetaService(state, client_ids=clients, admin_token=admin,
        provider=FakeProvider(), supervisor=NoWorker(), provider_key='offline-only')
    tokens = ('A' * 48, 'B' * 48, 'C' * 48)
    for client, token in zip(clients, tokens):
        service.auth.enroll(client, token, ['SYN-02'])
    service.controls.set(live_approved=True)
    body = {'model': 'gemini-3.8-flash', 'messages': [{'role': 'user',
        'content': 'Offline wheel smoke text.'}], 'max_completion_tokens': 32}
    with TestClient(create_app(service)) as app:
        for client, token in zip(clients, tokens):
            header = {'Authorization': f'Bearer {client}.{token}'}
            assert app.post('/v1/chat/completions', headers=header, json=body).status_code == 200
            mine = app.get('/beta/metadata', headers=header).json()
            assert mine['requests'] == 1 and len(mine['records']) == 1
            assert app.get('/beta/admin/metadata', headers=header).status_code == 401
        owner = app.get('/beta/admin/metadata',
            headers={'Authorization': f'Bearer {admin}'}).json()['metrics']
        assert owner['active_beta_users'] == 3 and owner['requests'] == 3
        assert app.get('/').status_code == app.get('/beta/admin').status_code == 200
    assert service._provider_key is None and service._admin_token is None
    for path in (service.journal.path, service.billing_journal.path,
                 service.ops_journal.path):
        value = path.read_text(encoding='utf-8')
        assert body['messages'][0]['content'] not in value and admin not in value
    print(json.dumps({'packaged_gateway': 'PASS', 'real_provider_calls': 0,
        'private_users': 3, 'free_beta': True}), flush=True)


if __name__ == '__main__':
    main()
