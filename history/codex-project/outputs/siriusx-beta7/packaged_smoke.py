"""Installed Beta.7 wheel smoke with two fake providers and no network."""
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

import siriusx_beta7
from siriusx_beta7.app import create_app
from siriusx_beta7.service import (
    GeminiOwnerService,
    InceptionOwnerService,
)


class GeminiFake:
    calls = 0

    async def close(self):
        pass

    async def count(self, _body, _key):
        return 12

    async def generate(self, _body, _key, _stream):
        self.calls += 1
        return ('offline response', {'promptTokenCount': 12,
            'cachedContentTokenCount': None, 'candidatesTokenCount': 2,
            'thoughtsTokenCount': None, 'totalTokenCount': 14},
            'gemini-3.8-flash', None, 1.0)


class InceptionFake:
    calls = 0

    async def close(self):
        pass

    async def generate(self, _body, _key):
        self.calls += 1
        return ('offline response', {'prompt_tokens': 12, 'completion_tokens': 2,
            'total_tokens': 14}, 'mercury-2.5', 1.0)


class NoWorker:
    def ready(self):
        return False

    def close(self):
        pass


def main():
    assert Path(siriusx_beta7.__file__).resolve().is_relative_to(TARGET)
    for name, cls, provider in (('GEMINI', GeminiOwnerService, GeminiFake()),
                                ('INCEPTION', InceptionOwnerService, InceptionFake())):
        state = Path(tempfile.mkdtemp(prefix='packaged-beta7-', dir=TARGET.parent))
        client, token = str(uuid4()), 'A' * 48
        service = cls(state, client_ids=(client,), provider=provider,
            supervisor=NoWorker(), provider_key='offline-only')
        service.auth.enroll(client, token, ['SYN-02'])
        service.controls.set(live_approved=True)
        body = {'model': service.model, 'messages': [{'role': 'user',
            'content': 'An ordinary packaged gateway request.'}],
            'max_completion_tokens': 32}
        with TestClient(create_app(service)) as app:
            assert app.get('/health/ready').json()['version'] == '0.1.0-beta.7'
            response = app.post('/v1/chat/completions', json=body,
                headers={'Authorization': f'Bearer {client}.{token}'})
            assert response.status_code == 200, response.text
            assert response.json()['strategy'] == 'NO_OP'
        assert provider.calls == 1 and service._provider_key is None
        assert body['messages'][0]['content'] not in service.journal.path.read_text()
    print('PACKAGED_BETA7_OFFLINE_PASS')


if __name__ == '__main__':
    main()
