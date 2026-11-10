"""Installed-wheel, fake-provider, no-network private gateway smoke."""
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

import siriusx_beta4
from siriusx_beta4.app import create_app
from siriusx_beta4.service import PrivateBetaService


class FakeProvider:
    async def close(self):
        pass

    async def count(self, body, _key):
        return max(1, len(json.dumps(body).encode()) // 4)

    async def generate(self, body, _key, _stream):
        count = max(1, len(json.dumps(body).encode()) // 4)
        return ('packaged answer', {'promptTokenCount': count,
            'cachedContentTokenCount': None, 'candidatesTokenCount': 2,
            'thoughtsTokenCount': None, 'totalTokenCount': count + 2},
            'gemini-3.8-flash', None, 4.0)


class NoWorker:
    def ready(self):
        return False

    def close(self):
        pass


def main():
    assert Path(siriusx_beta4.__file__).resolve().is_relative_to(TARGET)
    state = Path(tempfile.mkdtemp(prefix='packaged-private-beta-', dir=TARGET.parent))
    clients = (str(uuid4()), str(uuid4()))
    tokens = ('A' * 48, 'B' * 48)
    service = PrivateBetaService(state, client_ids=clients, provider=FakeProvider(),
        supervisor=NoWorker(), provider_key='offline-synthetic-key')
    for client, token in zip(clients, tokens):
        service.auth.enroll(client, token, ['SYN-02'])
    service.controls.set(live_approved=True, optimization_enabled=False)
    body = {'model': 'gemini-3.8-flash', 'messages': [{'role': 'user',
        'content': 'A normal private beta smoke question.'}], 'max_completion_tokens': 32}
    auth = tuple({'Authorization': f'Bearer {client}.{token}'} for client, token in zip(clients, tokens))
    with TestClient(create_app(service)) as app:
        responses = [app.post('/v1/chat/completions', headers=header, json=body)
                     for header in auth]
        metadata = [app.get('/beta/metadata', headers=header).json() for header in auth]
        dashboard = app.get('/')
    assert all(response.status_code == 200 and response.json()['strategy'] == 'NO_OP'
               for response in responses)
    assert dashboard.status_code == 200 and 'private beta' in dashboard.text
    assert all(len(value['records']) == len(value['billing']) == len(value['events']) == 1
               and 'spend' not in value for value in metadata)
    assert metadata[0]['records'][0]['client_id'] != metadata[1]['records'][0]['client_id']
    service.controls.set(shutdown=True, live_approved=False)
    assert service._provider_key is None
    for path in (service.journal.path, service.billing_journal.path, service.ops_journal.path):
        value = path.read_text(encoding='utf-8')
        assert 'offline-synthetic-key' not in value and body['messages'][0]['content'] not in value
    print(json.dumps({'packaged_gateway': 'PASS', 'real_provider_calls': 0,
                      'private_clients': 2, 'state_restored_off': True}), flush=True)


if __name__ == '__main__':
    main()
