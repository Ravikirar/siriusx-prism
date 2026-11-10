"""Offline delayed-header and safety checks. Every provider is a local mock."""
import asyncio
import json
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient
from siriusx_beta2.errors import BetaError, Code
from siriusx_beta2_stage7 import native_protocol, prism_gemini38_profile
from siriusx_beta6.adapter import MODEL as INCEPTION_MODEL
from siriusx_beta7.app import create_app
from siriusx_beta7.deadlines import (
    DEFAULT_DEADLINES,
    OwnerDeadlines,
    UpstreamPhaseTimeout,
)
from siriusx_beta7.providers import GeminiOwnerProvider, InceptionOwnerProvider
from siriusx_beta7.service import GeminiOwnerService, InceptionOwnerService
from siriusx_optimizer.gateway.providers import ProviderRoute

SECRET = 'synthetic-key-never-persist-beta7'
GEMINI_BODY = {'model': 'gemini-3.8-flash', 'messages': [
    {'role': 'user', 'content': 'Explain the result briefly.'}], 'max_completion_tokens': 64}
INCEPTION_BODY = {'model': INCEPTION_MODEL, 'messages': [
    {'role': 'user', 'content': 'Explain the result briefly.'}], 'max_completion_tokens': 64}


class NoWorker:
    def ready(self):
        return False

    def close(self):
        pass


def gemini_response():
    return {'modelVersion': 'gemini-3.8-flash',
        'candidates': [{'index': 0, 'content': {'parts': [{'text': 'offline answer'}]},
                        'finishReason': 'STOP'}],
        'usageMetadata': {'promptTokenCount': 12, 'candidatesTokenCount': 2,
                          'totalTokenCount': 14}}


def inception_response():
    return {'model': INCEPTION_MODEL, 'choices': [{'message': {'role': 'assistant',
        'content': 'offline answer'}, 'finish_reason': 'stop'}],
        'usage': {'prompt_tokens': 12, 'completion_tokens': 2, 'total_tokens': 14}}


async def delayed_provider(provider_name, delay, deadlines=DEFAULT_DEADLINES, cancelled=None):
    async def handler(request):
        try:
            await asyncio.sleep(delay)
        except asyncio.CancelledError:
            if cancelled is not None:
                cancelled.set()
            raise
        return httpx.Response(200, json=gemini_response() if provider_name == 'GEMINI'
                              else inception_response())

    transport = httpx.MockTransport(handler)
    if provider_name == 'GEMINI':
        provider = GeminiOwnerProvider(prism_gemini38_profile.LIMITS, transport=transport,
            base=prism_gemini38_profile.BASE, protocol=native_protocol, deadlines=deadlines)
        operation = provider.generate({'contents': [{'role': 'user',
            'parts': [{'text': 'offline'}]}], 'generationConfig': {}}, SECRET, False)
    else:
        provider = InceptionOwnerProvider(transport=transport, deadlines=deadlines)
        operation = provider.generate(INCEPTION_BODY, SECRET)
    try:
        result = await operation
        return result[0]
    finally:
        await provider.close()
        if provider_name == 'GEMINI':
            assert provider.client.is_closed


def test_explicit_phase_configuration_and_hard_limits():
    assert DEFAULT_DEADLINES.response_header_seconds == 60
    assert DEFAULT_DEADLINES.connect_seconds == 5
    assert DEFAULT_DEADLINES.write_seconds == 10
    assert DEFAULT_DEADLINES.body_seconds == 15
    assert DEFAULT_DEADLINES.total_seconds == 80
    for changes in ({'response_header_seconds': 61}, {'connect_seconds': 11},
                    {'body_seconds': 21}, {'total_seconds': 91},
                    {'response_header_seconds': float('nan')}):
        with pytest.raises(ValueError, match='BETA7_TIMEOUT_CONFIGURATION_INVALID'):
            OwnerDeadlines(**changes)


def test_mock_delayed_headers_5_29_35_59_and_over_60_seconds():
    async def check():
        async def one(name, delay, should_pass):
            if should_pass:
                assert await delayed_provider(name, delay) == 'offline answer'
            else:
                with pytest.raises(UpstreamPhaseTimeout) as error:
                    await delayed_provider(name, delay)
                assert error.value.stage == 'UPSTREAM_RESPONSE_HEADER_TIMEOUT'
        await asyncio.gather(*(one(name, delay, delay < 60)
            for name in ('GEMINI', 'INCEPTION')
            for delay in (5, 29, 35, 59, 61)))
    asyncio.run(check())


def test_header_cancellation_stops_mock_io_and_closes_clients():
    async def check():
        deadlines = OwnerDeadlines(connect_seconds=.1, write_seconds=.1,
            response_header_seconds=.2, body_seconds=.2, total_seconds=.5)
        for name in ('GEMINI', 'INCEPTION'):
            cancelled = asyncio.Event()
            with pytest.raises(UpstreamPhaseTimeout) as error:
                await delayed_provider(name, 2, deadlines, cancelled)
            assert error.value.stage == 'UPSTREAM_RESPONSE_HEADER_TIMEOUT'
            assert cancelled.is_set()
    asyncio.run(check())


def test_body_timeout_is_distinct_from_header_timeout():
    class SlowBody(httpx.AsyncByteStream):
        def __init__(self, value):
            self.value = value

        async def __aiter__(self):
            await asyncio.sleep(.4)
            yield json.dumps(self.value).encode()

    async def check():
        deadlines = OwnerDeadlines(connect_seconds=.1, write_seconds=.1,
            response_header_seconds=.2, body_seconds=.2, total_seconds=.5)
        for name in ('GEMINI', 'INCEPTION'):
            async def handler(_request, provider_name=name):
                value = gemini_response() if provider_name == 'GEMINI' else inception_response()
                return httpx.Response(200, stream=SlowBody(value))

            if name == 'GEMINI':
                provider = GeminiOwnerProvider(prism_gemini38_profile.LIMITS,
                    transport=httpx.MockTransport(handler),
                    base=prism_gemini38_profile.BASE, protocol=native_protocol,
                    deadlines=deadlines)
            else:
                provider = InceptionOwnerProvider(transport=httpx.MockTransport(handler),
                    deadlines=deadlines)
            try:
                with pytest.raises(UpstreamPhaseTimeout) as error:
                    if name == 'GEMINI':
                        await provider.generate({'contents': [{'role': 'user',
                            'parts': [{'text': 'offline'}]}], 'generationConfig': {}},
                            SECRET, False)
                    else:
                        await provider.generate(INCEPTION_BODY, SECRET)
                assert error.value.stage == 'READ_BODY_TIMEOUT'
            finally:
                await provider.close()
    asyncio.run(check())


def setup_service(tmp_path, monkeypatch, provider_name, provider):
    from pathlib import Path
    root = Path(__file__).resolve().parents[3]
    monkeypatch.setenv('SIRIUSX_PARENT_LEDGER_PATH', str(root / 'outputs/STAGING_BUDGET_LEDGER.json'))
    client, token = str(uuid4()), 'A' * 48
    cls = GeminiOwnerService if provider_name == 'GEMINI' else InceptionOwnerService
    service = cls(tmp_path / provider_name, client_ids=(client,),
        provider=provider, provider_key=SECRET, supervisor=NoWorker())
    service.auth.enroll(client, token, ['SYN-02'])
    service.controls.set(live_approved=True)
    return service, {'Authorization': f'Bearer {client}.{token}'}, (
        GEMINI_BODY if provider_name == 'GEMINI' else INCEPTION_BODY)


def test_both_gateway_routes_keep_privacy_and_spend_gates(tmp_path, monkeypatch):
    class FakeProvider:
        calls = 0

        async def close(self):
            pass

        async def count(self, _body, _key):
            return 12

        async def generate(self, _body, _key, *args):
            self.calls += 1
            if args:
                return ('offline answer', {'promptTokenCount': 12,
                    'cachedContentTokenCount': None, 'candidatesTokenCount': 2,
                    'thoughtsTokenCount': None, 'totalTokenCount': 14},
                    'gemini-3.8-flash', None, 1.0)
            return ('offline answer', {'prompt_tokens': 12,
                'completion_tokens': 2, 'total_tokens': 14}, INCEPTION_MODEL, 1.0)

    for name in ('GEMINI', 'INCEPTION'):
        provider = FakeProvider()
        service, headers, body = setup_service(tmp_path, monkeypatch, name, provider)
        with TestClient(create_app(service)) as app:
            assert app.get('/health/ready').json()['version'] == '0.1.0-beta.7'
            service.controls.set(privacy_allowed=False)
            blocked = app.post('/v1/chat/completions', json=body, headers=headers)
            assert blocked.status_code == 403
            service.controls.set(privacy_allowed=True)
            allowed = app.post('/v1/chat/completions', json=body, headers=headers)
            assert allowed.status_code == 200
            assert allowed.json()['strategy'] == 'NO_OP'
        assert provider.calls == 1
        assert service.ledger.snapshot()['cap_usd'] == '1.00'
        kept = ''.join(path.read_text(encoding='utf-8') for path in
            (service.journal.path, service.ops_journal.path) if path.exists())
        assert all(secret not in kept for secret in (SECRET, 'Explain the result briefly.',
            'offline answer', 'Authorization'))


def test_both_owner_gateways_accept_35_second_mocked_headers(tmp_path, monkeypatch):
    from pathlib import Path
    root = Path(__file__).resolve().parents[3]
    monkeypatch.setenv('SIRIUSX_PARENT_LEDGER_PATH', str(root / 'outputs/STAGING_BUDGET_LEDGER.json'))

    async def gemini_handler(request):
        if request.url.path.endswith(':countTokens'):
            return httpx.Response(200, json={'totalTokens': 12})
        await asyncio.sleep(35)
        return httpx.Response(200, json=gemini_response())

    async def inception_handler(_request):
        await asyncio.sleep(35)
        return httpx.Response(200, json=inception_response())

    gemini = GeminiOwnerProvider(prism_gemini38_profile.LIMITS,
        transport=httpx.MockTransport(gemini_handler),
        base=prism_gemini38_profile.BASE, protocol=native_protocol)
    inception = InceptionOwnerProvider(transport=httpx.MockTransport(inception_handler))

    async def one(name, provider):
        client, token = str(uuid4()), 'A' * 48
        cls = GeminiOwnerService if name == 'GEMINI' else InceptionOwnerService
        service = cls(tmp_path / name, client_ids=(client,), provider=provider,
            provider_key=SECRET, supervisor=NoWorker())
        service.auth.enroll(client, token, ['SYN-02'])
        service.controls.set(live_approved=True)
        body = GEMINI_BODY if name == 'GEMINI' else INCEPTION_BODY
        try:
            app = create_app(service)
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                         base_url='http://owner.local') as client_http:
                response = await client_http.post('/v1/chat/completions', json=body,
                    headers={'Authorization': f'Bearer {client}.{token}'})
                assert response.status_code == 200, response.text
                assert response.json()['strategy'] == 'NO_OP'
        finally:
            await service.close()

    async def check():
        await asyncio.gather(one('GEMINI', gemini), one('INCEPTION', inception))

    asyncio.run(check())


def test_disconnect_cancels_pending_provider_io_for_both_routes(tmp_path, monkeypatch):
    from pathlib import Path
    root = Path(__file__).resolve().parents[3]
    monkeypatch.setenv('SIRIUSX_PARENT_LEDGER_PATH', str(root / 'outputs/STAGING_BUDGET_LEDGER.json'))

    async def check_one(name):
        cancelled = asyncio.Event()
        disconnected_flag = asyncio.Event()

        async def handler(request):
            if name == 'GEMINI' and request.url.path.endswith(':countTokens'):
                return httpx.Response(200, json={'totalTokens': 12})
            try:
                await asyncio.sleep(2)
            except asyncio.CancelledError:
                cancelled.set()
                raise
            return httpx.Response(200, json=gemini_response() if name == 'GEMINI'
                                  else inception_response())

        if name == 'GEMINI':
            provider = GeminiOwnerProvider(prism_gemini38_profile.LIMITS,
                transport=httpx.MockTransport(handler), base=prism_gemini38_profile.BASE,
                protocol=native_protocol)
        else:
            provider = InceptionOwnerProvider(transport=httpx.MockTransport(handler))
        client, token = str(uuid4()), 'A' * 48
        cls = GeminiOwnerService if name == 'GEMINI' else InceptionOwnerService
        service = cls(tmp_path / name, client_ids=(client,), provider=provider,
            provider_key=SECRET, supervisor=NoWorker())
        service.auth.enroll(client, token, ['SYN-02'])
        service.controls.set(live_approved=True)

        async def disconnect_soon():
            await asyncio.sleep(.15)
            disconnected_flag.set()

        async def disconnected():
            return disconnected_flag.is_set()

        watcher = asyncio.create_task(disconnect_soon())
        try:
            with pytest.raises(BetaError) as error:
                await service.run_owner(str(uuid4()), client,
                    GEMINI_BODY if name == 'GEMINI' else INCEPTION_BODY,
                    False, disconnected)
            assert error.value.code is Code.CLIENT_DISCONNECTED
            assert cancelled.is_set()
        finally:
            await watcher
            await service.close()
        if name == 'GEMINI':
            assert provider.client.is_closed

    async def check():
        await asyncio.gather(check_one('GEMINI'), check_one('INCEPTION'))

    asyncio.run(check())


def test_gateway_timeout_reports_closed_stage_without_secrets(tmp_path, monkeypatch):
    deadlines = OwnerDeadlines(connect_seconds=.1, write_seconds=.1,
        response_header_seconds=.2, body_seconds=.2, total_seconds=.5)

    async def gemini_handler(request):
        if request.url.path.endswith(':countTokens'):
            return httpx.Response(200, json={'totalTokens': 12})
        await asyncio.sleep(2)
        return httpx.Response(200, json=gemini_response())

    async def inception_handler(_request):
        await asyncio.sleep(2)
        return httpx.Response(200, json=inception_response())

    providers = {
        'GEMINI': GeminiOwnerProvider(prism_gemini38_profile.LIMITS,
            transport=httpx.MockTransport(gemini_handler),
            base=prism_gemini38_profile.BASE, protocol=native_protocol, deadlines=deadlines),
        'INCEPTION': InceptionOwnerProvider(transport=httpx.MockTransport(inception_handler),
                                           deadlines=deadlines),
    }
    for name, provider in providers.items():
        from pathlib import Path
        root = Path(__file__).resolve().parents[3]
        monkeypatch.setenv('SIRIUSX_PARENT_LEDGER_PATH', str(root / 'outputs/STAGING_BUDGET_LEDGER.json'))
        client, token = str(uuid4()), 'A' * 48
        cls = GeminiOwnerService if name == 'GEMINI' else InceptionOwnerService
        service = cls(tmp_path / name, client_ids=(client,), provider=provider,
            provider_key=SECRET, supervisor=NoWorker(), deadlines=deadlines)
        service.auth.enroll(client, token, ['SYN-02'])
        service.controls.set(live_approved=True)
        body = GEMINI_BODY if name == 'GEMINI' else INCEPTION_BODY
        with TestClient(create_app(service)) as app:
            response = app.post('/v1/chat/completions', json=body,
                headers={'Authorization': f'Bearer {client}.{token}'})
            assert response.status_code == 504
            assert response.json()['error']['code'] == 'UPSTREAM_RESPONSE_HEADER_TIMEOUT'
            assert SECRET not in response.text and body['messages'][0]['content'] not in response.text
        assert service.breaker.consecutive == 1


def test_loopback_socket_closes_after_header_timeout():
    """A local TCP peer, with no provider access, observes both socket closes."""
    async def check_one(name):
        peer_closed = asyncio.Event()

        async def server_handler(reader, writer):
            try:
                await reader.read(4096)
                while await reader.read(4096):
                    pass
                peer_closed.set()
            finally:
                writer.close()
                await writer.wait_closed()

        server = await asyncio.start_server(server_handler, '127.0.0.1', 0)
        port = server.sockets[0].getsockname()[1]
        deadlines = OwnerDeadlines(connect_seconds=.2, write_seconds=.2,
            response_header_seconds=.3, body_seconds=.2, total_seconds=.6)
        if name == 'GEMINI':
            provider = GeminiOwnerProvider(prism_gemini38_profile.LIMITS,
                base=f'http://127.0.0.1:{port}/models/gemini-3.8-flash',
                protocol=native_protocol, deadlines=deadlines)
        else:
            provider = InceptionOwnerProvider(deadlines=deadlines)
            provider.route = ProviderRoute(provider='INCEPTION', model=INCEPTION_MODEL,
                endpoint=f'http://127.0.0.1:{port}/v1/chat/completions', allow_local_http=True)
        try:
            with pytest.raises(UpstreamPhaseTimeout) as error:
                if name == 'GEMINI':
                    await provider.generate({'contents': [{'role': 'user',
                        'parts': [{'text': 'offline'}]}], 'generationConfig': {}}, SECRET, False)
                else:
                    await provider.generate(INCEPTION_BODY, SECRET)
            assert error.value.stage == 'UPSTREAM_RESPONSE_HEADER_TIMEOUT'
        finally:
            await provider.close()
            server.close()
            await server.wait_closed()
        await asyncio.wait_for(peer_closed.wait(), 2)

    async def check():
        await asyncio.gather(check_one('GEMINI'), check_one('INCEPTION'))

    asyncio.run(check())
