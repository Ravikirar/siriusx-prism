"""Byte-exact SSE relay, lifecycle cleanup, and no upstream replay."""
import json
import gzip
import anyio
import httpx
import pytest
from fastapi.testclient import TestClient
from siriusx_optimizer.gateway.streaming import StreamingFailure, relay_bytes
from siriusx_optimizer.gateway.providers import ProviderHTTP, ProviderRoute
from test_gateway import HEADERS, gateway_factory, payload
SSE = 'data: {"choices":[{"delta":{"content":"नमस्ते 🌍"}}]}\r\n\r\ndata: {"choices":[{"delta":{"tool_calls":[{"function":{"arguments":"{\\"id\\":50}"}}]}}]}\n\ndata: [DONE]\n\n'.encode()

class ChunkStream(httpx.AsyncByteStream):

    def __init__(self, chunks, failure=None):
        self.chunks = chunks
        self.failure = failure
        self.closed = False

    async def __aiter__(self):
        for chunk in self.chunks:
            yield chunk
        if self.failure is not None:
            raise self.failure

    async def aclose(self):
        self.closed = True

@pytest.mark.parametrize('split', ['single_bytes', 'split_lines', 'one_chunk', 'partial_json', 'multiple_events'])
def test_stream_sse_fragmentation_is_lossless(split, gateway_factory):
    if split == 'single_bytes':
        chunks = [SSE[i:i + 1] for i in range(len(SSE))]
    elif split == 'split_lines':
        chunks = [SSE[i:i + 7] for i in range(0, len(SSE), 7)]
    elif split == 'partial_json':
        chunks = [SSE[:13], SSE[13:20], SSE[20:61], SSE[61:]]
    elif split == 'multiple_events':
        chunks = [SSE[:-4], SSE[-4:]]
    else:
        chunks = [SSE]
    stream = ChunkStream(chunks)

    async def async_provider_fixture_1(request):
        return httpx.Response(200, stream=stream, headers={'content-type': 'text/event-stream'})
    app, _, observed = gateway_factory(handler=async_provider_fixture_1)
    request = payload(stream=True)
    with TestClient(app) as client:
        with client.stream('POST', '/v1/chat/completions', headers=HEADERS, json=request) as response:
            assert response.status_code == 200
            content = b''.join(response.iter_raw())
    assert content == SSE and stream.closed and (len(observed) == 1)
    assert json.loads(observed[0]['body']) == request
    assert 'authorization' not in observed[0]['request'].headers

def test_streaming_bypass_preserves_original_body(gateway_factory):

    def crash(*args):
        pytest.fail('Bypass must skip optimizer')
    stream = ChunkStream([SSE[:25], SSE[25:]])

    async def async_provider_fixture_2(req):
        return httpx.Response(200, stream=stream, headers={'content-type': 'text/event-stream'})
    app, _, observed = gateway_factory(candidates=crash, handler=async_provider_fixture_2)
    raw = json.dumps(payload(stream=True), ensure_ascii=False, indent=2).encode()
    with TestClient(app) as client:
        response = client.post('/v1/chat/completions', headers=HEADERS | {'X-SiriusX-Bypass': 'true'}, content=raw)
    assert response.content == SSE and observed[0]['body'] == raw and stream.closed

def test_streaming_optimizer_failure_is_policy_gated_raw_once(gateway_factory):

    def crash(*args):
        raise RuntimeError('SECRET_OPTIMIZER_ERROR')
    stream = ChunkStream([SSE[i:i + 5] for i in range(0, len(SSE), 5)])

    async def async_provider_fixture_3(req):
        return httpx.Response(200, stream=stream, headers={'content-type': 'text/event-stream'})
    app, _, observed = gateway_factory(candidates=crash, handler=async_provider_fixture_3)
    raw = json.dumps(payload(stream=True), ensure_ascii=False, indent=3).encode()
    with TestClient(app) as client:
        response = client.post('/v1/chat/completions', headers=HEADERS, content=raw)
    assert response.status_code == 200 and response.content == SSE
    assert len(observed) == 1 and observed[0]['body'] == raw and stream.closed

def test_nonstream_fragmented_body_and_tool_call_json_are_preserved(gateway_factory):
    body = json.dumps({'choices': [{'message': {'role': 'assistant', 'tool_calls': [{'id': 'call_1', 'type': 'function', 'function': {'name': 'lookup', 'arguments': '{"id":"नमस्ते 🌍"}'}}]}}]}, ensure_ascii=False).encode()
    stream = ChunkStream([body[i:i + 1] for i in range(len(body))])

    async def async_provider_fixture_4(req):
        return httpx.Response(200, stream=stream, headers={'content-type': 'application/json'})
    app, _, _ = gateway_factory(handler=async_provider_fixture_4)
    with TestClient(app) as client:
        response = client.post('/v1/chat/completions', headers=HEADERS, json=payload())
    assert response.status_code == 200 and response.content == body and stream.closed

def test_nonstream_mid_body_timeout_returns_safe_504(gateway_factory, caplog):
    stream = ChunkStream([b'{"partial":"SECRET'], httpx.ReadTimeout('SECRET_READ_TIMEOUT'))

    async def async_provider_fixture_5(req):
        return httpx.Response(200, stream=stream)
    app, _, observed = gateway_factory(handler=async_provider_fixture_5)
    with TestClient(app) as client:
        response = client.post('/v1/chat/completions', headers=HEADERS, json=payload())
    assert response.status_code == 504 and len(observed) == 1 and stream.closed
    assert 'SECRET' not in response.text + caplog.text

def test_nonstream_response_size_limit_closes_upstream(gateway_factory):
    stream = ChunkStream([b'A' * 100])

    async def async_provider_fixture_6(req):
        return httpx.Response(200, stream=stream)
    app, _, _ = gateway_factory(handler=async_provider_fixture_6, max_response_bytes=64)
    with TestClient(app) as client:
        response = client.post('/v1/chat/completions', headers=HEADERS, json=payload())
    assert response.status_code == 502 and stream.closed

def test_direct_relay_never_discards_partial_json_on_timeout():

    async def scenario():
        prefix = b'data: {"content":"partial'
        stream = ChunkStream([prefix], httpx.ReadTimeout('SECRET_TIMEOUT'))

        async def async_provider_fixture_7(req):
            return httpx.Response(200, stream=stream)
        transport = httpx.MockTransport(async_provider_fixture_7)
        provider = ProviderHTTP(transport=transport)
        exchange = await provider.open(ProviderRoute(provider='TEST', model='MODEL', endpoint='https://upstream.invalid/v1'), b'{}', 'Bearer TEST_DATA_FAKE', stream=True)
        output = []
        with pytest.raises(StreamingFailure) as error:
            async for chunk in relay_bytes(exchange):
                output.append(chunk)
        assert b''.join(output) == prefix and stream.closed and exchange.closed
        assert 'SECRET' not in str(error.value) and error.value.__context__ is None
        assert 'authorization' not in exchange.response.request.headers
    anyio.run(scenario)

def test_compressed_stream_passes_raw_bytes_without_reencoding():

    async def scenario():
        compressed = gzip.compress(SSE)
        stream = ChunkStream([compressed[i:i + 3] for i in range(0, len(compressed), 3)])

        async def async_provider_fixture_8(req):
            return httpx.Response(200, stream=stream, headers={'content-encoding': 'gzip'})
        provider = ProviderHTTP(transport=httpx.MockTransport(async_provider_fixture_8))
        exchange = await provider.open(ProviderRoute(provider='TEST', model='MODEL', endpoint='https://upstream.invalid/v1'), b'{}', 'Bearer TEST_DATA_FAKE', stream=True)
        assert b''.join([chunk async for chunk in relay_bytes(exchange)]) == compressed
        assert stream.closed
    anyio.run(scenario)

def asgi_scope(body, spec='2.0'):
    return {'type': 'http', 'asgi': {'version': '3.0', 'spec_version': spec}, 'http_version': '1.1', 'method': 'POST', 'scheme': 'https', 'path': '/v1/chat/completions', 'raw_path': b'/v1/chat/completions', 'query_string': b'', 'root_path': '', 'server': ('gateway.invalid', 443), 'client': ('127.0.0.1', 12345), 'headers': [(b'authorization', HEADERS['authorization'].encode()), (b'content-type', b'application/json')], 'state': {}}

@pytest.mark.parametrize('mode', ['disconnect', 'disconnect_v24', 'send_failure', 'task_cancellation'])
def test_disconnect_and_cancellation_release_upstream(mode, gateway_factory):

    async def scenario():
        first_chunk = anyio.Event()

        class Blocking(ChunkStream):

            async def __aiter__(self):
                yield b'data: partial\n'
                await anyio.sleep_forever()
        stream = Blocking([])

        async def async_provider_fixture_9(req):
            return httpx.Response(200, stream=stream, headers={'content-type': 'text/event-stream'})
        app, _, observed = gateway_factory(handler=async_provider_fixture_9)
        body = json.dumps(payload(stream=True)).encode()
        received = False

        async def receive():
            nonlocal received
            if not received:
                received = True
                return {'type': 'http.request', 'body': body, 'more_body': False}
            await first_chunk.wait()
            if mode in {'disconnect', 'disconnect_v24'}:
                return {'type': 'http.disconnect'}
            await anyio.sleep_forever()

        async def send(message):
            if message['type'] == 'http.response.body' and message.get('body'):
                first_chunk.set()
                if mode == 'send_failure':
                    raise OSError('Client gone')
        with anyio.fail_after(5):
            if mode == 'task_cancellation':
                async with anyio.create_task_group() as group:
                    group.start_soon(app, asgi_scope(body), receive, send)
                    await first_chunk.wait()
                    group.cancel_scope.cancel()
            else:
                await app(asgi_scope(body, '2.4' if mode in {'send_failure', 'disconnect_v24'} else '2.0'), receive, send)
        assert stream.closed and len(observed) == 1
        assert 'authorization' not in observed[0]['request'].headers
    anyio.run(scenario)

def test_gateway_stream_timeout_leaves_delivered_fragment_intact_and_closes(gateway_factory, caplog):

    async def scenario():
        fragment = b'data: {"content":"unfinished'
        stream = ChunkStream([fragment], httpx.ReadTimeout('SECRET_UPSTREAM_TIMEOUT'))

        async def async_provider_fixture_10(req):
            return httpx.Response(200, stream=stream, headers={'content-type': 'text/event-stream'})
        app, _, observed = gateway_factory(handler=async_provider_fixture_10)
        body = json.dumps(payload(stream=True)).encode()
        received = False
        sent = []

        async def receive():
            nonlocal received
            if not received:
                received = True
                return {'type': 'http.request', 'body': body, 'more_body': False}
            await anyio.sleep_forever()

        async def send(message):
            sent.append(message)
        with pytest.raises(StreamingFailure) as error:
            await app(asgi_scope(body, '2.4'), receive, send)
        assert 'SECRET' not in str(error.value) + caplog.text
        assert b''.join((item.get('body', b'') for item in sent if item['type'] == 'http.response.body')) == fragment
        assert stream.closed and len(observed) == 1
        assert 'authorization' not in observed[0]['request'].headers
    anyio.run(scenario)

def test_cancellation_while_connecting_does_not_retry(gateway_factory):

    async def scenario():
        entered = anyio.Event()

        async def handler(request):
            entered.set()
            await anyio.sleep_forever()
        provider = ProviderHTTP(transport=httpx.MockTransport(handler))
        route = ProviderRoute(provider='TEST', model='MODEL', endpoint='https://upstream.invalid/v1')

        async def work():
            await provider.open(route, b'{}', 'Bearer TEST_DATA_FAKE', stream=True)
        async with anyio.create_task_group() as group:
            group.start_soon(work)
            await entered.wait()
            group.cancel_scope.cancel()
    anyio.run(scenario)

@pytest.mark.parametrize('streaming', [True, False])
def test_disconnect_before_upstream_headers_cancels_request(streaming, gateway_factory):

    async def scenario():
        entered = anyio.Event()
        cancelled = anyio.Event()
        seen = []

        async def handler(request):
            seen.append(request)
            entered.set()
            try:
                await anyio.sleep_forever()
            finally:
                cancelled.set()
        from siriusx_optimizer.gateway.app import create_app
        _, pipeline, _ = gateway_factory()
        app = create_app(pipeline, provider_http=ProviderHTTP(transport=httpx.MockTransport(handler)))
        body = json.dumps(payload(stream=streaming)).encode()
        received = False

        async def receive():
            nonlocal received
            if not received:
                received = True
                return {'type': 'http.request', 'body': body, 'more_body': False}
            await entered.wait()
            return {'type': 'http.disconnect'}

        async def send(message):
            pass
        with anyio.fail_after(5):
            await app(asgi_scope(body, '2.4'), receive, send)
        assert cancelled.is_set() and len(seen) == 1
        assert 'authorization' not in seen[0].headers
    anyio.run(scenario)

def test_cleanup_exception_does_not_leak_sensitive_text(gateway_factory, caplog):

    class BadClose(ChunkStream):

        async def aclose(self):
            self.closed = True
            raise RuntimeError('SECRET_CLEANUP_EXCEPTION')
    stream = BadClose([b'{"ok":true}'])

    async def async_provider_fixture_11(req):
        return httpx.Response(200, stream=stream, headers={'content-type': 'application/json'})
    app, _, observed = gateway_factory(handler=async_provider_fixture_11)
    with TestClient(app) as client:
        response = client.post('/v1/chat/completions', headers=HEADERS, json=payload())
    assert response.status_code == 502 and stream.closed
    assert 'SECRET' not in response.text + caplog.text
    assert 'authorization' not in observed[0]['request'].headers

def test_nonstream_disconnect_cancels_buffering_and_closes(gateway_factory):

    async def scenario():
        entered = anyio.Event()

        class Blocking(ChunkStream):

            async def __aiter__(self):
                entered.set()
                yield b'partial response'
                await anyio.sleep_forever()
        stream = Blocking([])

        async def async_provider_fixture_12(req):
            return httpx.Response(200, stream=stream)
        app, _, observed = gateway_factory(handler=async_provider_fixture_12)
        body = json.dumps(payload(stream=False)).encode()
        received = False

        async def receive():
            nonlocal received
            if not received:
                received = True
                return {'type': 'http.request', 'body': body, 'more_body': False}
            await entered.wait()
            return {'type': 'http.disconnect'}

        async def send(message):
            pass
        with anyio.fail_after(5):
            await app(asgi_scope(body, '2.4'), receive, send)
        assert stream.closed and len(observed) == 1
        assert 'authorization' not in observed[0]['request'].headers
    anyio.run(scenario)
