"""Deterministic malformed structure corpus and randomized byte-boundary SSE properties."""
import json
from random import Random
import anyio
import httpx
import pytest
from fastapi.testclient import TestClient
from siriusx_optimizer.gateway.providers import ProviderHTTP, ProviderRoute
from siriusx_optimizer.gateway.streaming import relay_bytes, StreamingFailure
from .conftest import AUDIT_AUTH

@pytest.mark.parametrize('seed', range(30))
def test_fuzz_invalid_message_structures_never_reach_provider(adversarial_gateway, seed):
    rng = Random(seed)
    invalid = [None, True, False, 0, -1, 1.5, '秘密', [], ['not a message'], {'role': 'admin', 'content': '秘密'}, {'role': 'user'}, {'role': 'user', 'content': {}}, {'role': 'user', 'content': [{'type': 'text', 'text': []}]}, {'role': 'tool', 'content': 'secret', 'tool_calls': {}}, {'role': 'user', 'content': [{'type': 'image_url', 'image_url': {}}]}]
    app, _, sent = adversarial_gateway()
    with TestClient(app) as client:
        for _ in range(12):
            response = client.post('/v1/chat/completions', headers={'authorization': AUDIT_AUTH}, json={'model': 'MODEL', 'messages': [rng.choice(invalid)]})
            assert response.status_code == 400 and (not sent) and ('秘密' not in response.text)

@pytest.mark.parametrize('body', [b'', b'{', b'[]', b'null', b'\xff', b'{"model":"MODEL","messages":[],"stream":1}', b'{"model":"MODEL","messages":[],"x":NaN}', b'{"model":"MODEL","messages":[],"x":Infinity}', b'{"model":"MODEL","messages":[],"x":{"a":1,"a":2}}', b'{"model":"MODEL","messages":[{"role":"user","content":"\\ud800"}]}'], ids=['empty', 'truncated', 'array', 'null', 'invalid-utf8', 'bad-stream', 'nan', 'infinity', 'duplicate-nested-key', 'unpaired-content-surrogate'])
def test_malformed_json_corpus_is_sanitized_and_not_forwarded(adversarial_gateway, body):
    app, _, sent = adversarial_gateway()
    with TestClient(app) as client:
        response = client.post('/v1/chat/completions', headers={'authorization': AUDIT_AUTH}, content=body)
    assert response.status_code == 400 and (not sent)

class FragmentStream(httpx.AsyncByteStream):

    def __init__(self, chunks, failure=None):
        self.chunks, self.failure, self.closed = (chunks, failure, False)

    async def __aiter__(self):
        for chunk in self.chunks:
            yield chunk
        if self.failure:
            raise self.failure

    async def aclose(self):
        self.closed = True

@pytest.mark.parametrize('seed', range(40))
def test_sse_arbitrary_partitions_preserve_unicode_tool_arguments_and_partial_tail(seed):
    rng = Random(seed)
    content = 'नमस्ते दुनिया 🔐 é 中文 😈'
    events = ['data: ' + json.dumps({'choices': [{'delta': {'content': content}}]}, ensure_ascii=False), 'data: ' + json.dumps({'choices': [{'delta': {'tool_calls': [{'id': 'call_50', 'type': 'function', 'function': {'name': 'lookup', 'arguments': '{"id":"秘密","amount":50}'}}]}}]}, ensure_ascii=False), 'data: [DONE]']
    wire = ('\r\n\r\n'.join(events) + '\n\ndata: {"incomplete":').encode()
    chunks = []
    offset = 0
    while offset < len(wire):
        length = rng.randrange(1, 35)
        chunks.append(wire[offset:offset + length])
        offset += length

    async def scenario():
        stream = FragmentStream(chunks)

        async def async_provider_fixture_1(request):
            return httpx.Response(200, stream=stream)
        provider = ProviderHTTP(transport=httpx.MockTransport(async_provider_fixture_1))
        exchange = await provider.open(ProviderRoute(provider='AUDIT', model='MODEL', endpoint='https://audit.invalid/v1'), b'{}', AUDIT_AUTH, stream=True)
        received = b''.join([chunk async for chunk in relay_bytes(exchange)])
        assert received == wire and content in received.decode('utf-8') and stream.closed and exchange.closed
        assert 'authorization' not in exchange.response.request.headers
    anyio.run(scenario)

@pytest.mark.parametrize('fault', [httpx.ReadTimeout('秘密'), ValueError('秘密')])
def test_stream_failure_preserves_prefix_and_never_fabricates_completion(fault):

    async def scenario():
        prefix = b'data: {"text":"partial'
        stream = FragmentStream([prefix[:8], prefix[8:]], fault)

        async def async_provider_fixture_2(request):
            return httpx.Response(200, stream=stream)
        provider = ProviderHTTP(transport=httpx.MockTransport(async_provider_fixture_2))
        exchange = await provider.open(ProviderRoute(provider='AUDIT', model='MODEL', endpoint='https://audit.invalid/v1'), b'{}', AUDIT_AUTH, stream=True)
        received = []
        with pytest.raises(StreamingFailure) as error:
            async for chunk in relay_bytes(exchange):
                received.append(chunk)
        assert b''.join(received) == prefix and b'[DONE]' not in b''.join(received)
        assert '秘密' not in str(error.value) and error.value.__context__ is None and stream.closed
    anyio.run(scenario)
