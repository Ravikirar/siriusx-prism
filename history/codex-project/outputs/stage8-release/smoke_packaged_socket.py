"""One real loopback HTTP startup/shutdown check using installed wheels and mocks."""
from __future__ import annotations

import asyncio
import os
import socket
from uuid import uuid4

import httpx
import uvicorn
from smoke_packaged_gateway import KEY, SMOKE, Provider, Supervisor, packaged, state


async def run() -> None:
    from siriusx_beta2.app import create_app
    from siriusx_beta2.qualified_service import QualifiedBetaService

    packaged('r5')
    os.environ['SIRIUSX_PARENT_LEDGER_PATH'] = str(
        (SMOKE / 'parent-ledger.json').resolve())
    original, transformed = QualifiedBetaService._candidate(5)
    folder, _controls, headers = state(f'socket-http-{uuid4()}')
    provider = Provider(original, transformed)
    service = QualifiedBetaService(folder, provider=provider,
        supervisor=Supervisor(), provider_key=KEY)
    config = uvicorn.Config(create_app(service), host='127.0.0.1', port=0,
        lifespan='on', access_log=False, log_config=None)
    server = uvicorn.Server(config)
    listener = socket.socket()
    listener.bind(('127.0.0.1', 0))
    listener.listen(16)
    port = listener.getsockname()[1]
    task = asyncio.create_task(server.serve(sockets=[listener]))
    try:
        async with asyncio.timeout(10):
            while not server.started:
                await asyncio.sleep(0.01)
        async with httpx.AsyncClient(base_url=f'http://127.0.0.1:{port}',
                                     timeout=10) as client:
            health = await client.get('/health/ready')
            response = await client.post('/v1/chat/completions',
                headers=headers, json={'case': 'SYN-05', 'stream': False})
        assert health.status_code == response.status_code == 200, (
            health.status_code, response.status_code,
            response.json().get('error', {}).get('code'))
        assert service.journal.records()[-1]['strategy'] == 'DEDUPLICATE'
    finally:
        server.should_exit = True
        await asyncio.wait_for(task, timeout=10)
        listener.close()
    assert provider.closed
    (SMOKE / 'socket-smoke.json').write_text(
        '{"startup":"PASS","shutdown":"PASS","local_http":"PASS"}\n',
        encoding='utf-8')
    print('PACKAGED_LOOPBACK_STARTUP_SHUTDOWN PASS')


if __name__ == '__main__':
    asyncio.run(run())
