"""Offline probe of the real isolated owner dedupe worker; no provider HTTP."""
import asyncio
import json
import os
import tempfile
from pathlib import Path
from uuid import uuid4

from siriusx_beta3.service import OwnerService, OwnerSupervisor
from siriusx_optimizer.plugins import PluginSpec


class FixtureProvider:
    async def close(self):
        pass

    async def count(self, body, _key):
        return max(1, len(json.dumps(body, ensure_ascii=False).encode()) // 4)

    async def generate(self, body, _key, _stream):
        count = await self.count(body, _key)
        return ('Synthetic answer', {'promptTokenCount': count,
            'cachedContentTokenCount': None, 'candidatesTokenCount': 2,
            'thoughtsTokenCount': None, 'totalTokenCount': count + 2},
            'gemini-3.8-flash', None, 12.0)


async def exercise():
    root = Path(__file__).resolve().parents[1]
    os.environ['SIRIUSX_PARENT_LEDGER_PATH'] = str(root / 'outputs/STAGING_BUDGET_LEDGER.json')
    owner = str(uuid4())
    unit = 'Invoice date 2026-09-27. Preserve 50, not 500. Never exclude नमस्ते. ' + 'alpha ' * 50
    doc = {'source': 'owner_fixture', 'content': unit}
    body = {'model': 'gemini-3.8-flash', 'messages': [
        {'role': 'system', 'content': 'Keep exact facts.'},
        {'role': 'user', 'content': 'Summarize this evidence.'}],
        'retrieved_documents': [doc.copy() for _ in range(24)],
        'max_completion_tokens': 128}
    with tempfile.TemporaryDirectory(prefix='siriusx-worker-probe-',
                                     ignore_cleanup_errors=True) as folder:
        supervisor = OwnerSupervisor()
        supervisor.startup(warm_workers=1, timeout_seconds=15)
        probe = supervisor.call(PluginSpec(module='siriusx_beta3.worker',
            function='transform'), {'documents': body['retrieved_documents']},
            timeout_ms=500)
        print('DIRECT_WORKER_SUCCESS', probe.success, flush=True)
        print('DIRECT_WORKER_FAILURE', probe.failure.code if probe.failure else 'NONE', flush=True)
        supervisor.startup(warm_workers=1, timeout_seconds=15)
        service = OwnerService(Path(folder), owner_client_id=owner,
            provider=FixtureProvider(), supervisor=supervisor,
            provider_key='offline-fixture-key')
        service.auth.enroll(owner, 'T' * 48, ['SYN-02'])
        service.controls.set(live_approved=True)
        try:
            async def connected():
                return False
            result = await service.run_owner(str(uuid4()), owner, body, False, connected)
            record = service.journal.records()[-1]
            print('STRATEGY', result[3], flush=True)
            print('REASON', record['reason_code'], flush=True)
            print('BEFORE', record['original_tokens'], flush=True)
            print('AFTER', record['forwarded_tokens'], flush=True)
            print('WORKER_READY', supervisor.ready(), flush=True)
            assert result[3] == 'DEDUPLICATE', result[3]
            assert record['original_tokens'] - record['forwarded_tokens'] >= 2000
            assert record['quality'] == 'PASS'
            print('ISOLATED_OWNER_DEDUPE_OFFLINE_PASS', flush=True)
            print('REMOVED_TOKENS', record['original_tokens'] - record['forwarded_tokens'], flush=True)
        finally:
            await service.close()


if __name__ == '__main__':
    from multiprocessing import freeze_support
    freeze_support()
    asyncio.run(exercise())
