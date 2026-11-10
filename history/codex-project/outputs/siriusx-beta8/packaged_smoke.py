"""Installed Beta.8 wheel smoke using synthetic fixtures only; no network."""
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

import siriusx_beta8
from siriusx_beta8.app import create_app
from siriusx_beta8.response import normalize
from siriusx_beta8.service import InceptionOwnerService


class FixtureProvider:
    calls = 0

    async def close(self):
        pass

    async def generate(self, _body, _key):
        self.calls += 1
        text, usage, model = normalize({'model': 'mercury-2.5',
            'choices': [{'message': {'role': 'assistant', 'content': 'offline answer'},
                         'finish_reason': 'stop'}], 'usage': None})
        return text, usage, model, 1.0


class NoWorker:
    def ready(self):
        return False

    def close(self):
        pass


def main():
    assert Path(siriusx_beta8.__file__).resolve().is_relative_to(TARGET)
    state = Path(tempfile.mkdtemp(prefix='packaged-beta8-', dir=TARGET.parent))
    client, token = str(uuid4()), 'A' * 48
    provider = FixtureProvider()
    service = InceptionOwnerService(state, client_ids=(client,), provider=provider,
        supervisor=NoWorker(), provider_key='offline-only')
    service.auth.enroll(client, token, ['SYN-02'])
    service.controls.set(live_approved=True)
    body = {'model': service.model, 'messages': [{'role': 'user',
        'content': 'An ordinary packaged gateway request.'}],
        'max_completion_tokens': 32}
    with TestClient(create_app(service)) as app:
        assert app.get('/health/ready').json()['version'] == '0.1.0-beta.8'
        response = app.post('/v1/chat/completions', json=body,
            headers={'Authorization': f'Bearer {client}.{token}'})
        assert response.status_code == 200, response.status_code
        value = response.json()
        assert value['choices'][0]['message']['content'] == 'offline answer'
        assert value['choices'][0]['finish_reason'] == 'stop'
        assert value['model'] == 'mercury-2.5' and value['strategy'] == 'NO_OP'
    assert provider.calls == 1 and service._provider_key is None
    assert body['messages'][0]['content'] not in service.journal.path.read_text()
    print('PACKAGED_BETA8_OFFLINE_PASS')


if __name__ == '__main__':
    main()
