"""Offline owner request regression: fake provider, no network or real key."""
import json
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from siriusx_beta2.errors import Code
from siriusx_beta3.adapter import native
from siriusx_beta3.app import create_app
from siriusx_beta3.service import OwnerService, OwnerSupervisor
from siriusx_beta3.worker import transform
from siriusx_optimizer.plugins import PluginSpec

MODEL = 'gemini-3.8-flash'
SECRET = 'synthetic-test-secret-that-must-never-be-written'


class FakeProvider:
    def __init__(self, *, error=None):
        self.error = error
        self.counted = []
        self.generated = []

    async def close(self):
        pass

    async def count(self, body, _key):
        self.counted.append(body)
        return max(1, len(json.dumps(body, ensure_ascii=False).encode()) // 4)

    async def generate(self, body, _key, stream):
        from siriusx_beta2.errors import BetaError
        if self.error is not None:
            raise BetaError(Code.UPSTREAM, 502, provider_status=self.error)
        self.generated.append((body, stream))
        count = max(1, len(json.dumps(body, ensure_ascii=False).encode()) // 4)
        usage = {'promptTokenCount': count, 'cachedContentTokenCount': None,
                 'candidatesTokenCount': 2, 'thoughtsTokenCount': None,
                 'totalTokenCount': count + 2}
        text = ('{"status":"ok"}' if body['generationConfig'].get('responseMimeType') == 'application/json'
                else 'owner answer')
        return text, usage, MODEL, None, 12.0


class FakeSupervisor:
    def __init__(self, ready=True):
        self.available = ready

    def ready(self):
        return self.available

    def call(self, _spec, value, **_kwargs):
        return SimpleNamespace(success=True, value=transform(value))

    def close(self):
        pass


@pytest.fixture
def harness(tmp_path):
    def make(*, provider=None, supervisor=None, live=True, optimize=True):
        owner = str(uuid4())
        token = 'A' * 48
        provider = provider or FakeProvider()
        service = OwnerService(tmp_path / owner, owner_client_id=owner, provider=provider,
            supervisor=supervisor or FakeSupervisor(), provider_key=SECRET)
        service.auth.enroll(owner, token, ['SYN-02'])
        service.controls.set(live_approved=live, optimization_enabled=optimize)
        headers = {'Authorization': f'Bearer {owner}.{token}'}
        return service, provider, headers
    return make


def short(text='Hello, Prism.'):
    return {'model': MODEL, 'messages': [{'role': 'user', 'content': text}],
            'temperature': 0, 'max_completion_tokens': 64}


def duplicate():
    message = 'Invoice date 2026-09-27. Preserve 50, not 500. Never exclude नमस्ते. ' + 'alpha ' * 50
    doc = {'source': 'owner_fixture', 'content': message}
    return {'model': MODEL, 'messages': [{'role': 'system', 'content': 'Keep exact facts.'},
            {'role': 'user', 'content': 'Summarize this evidence.'}],
            'retrieved_documents': [doc.copy() for _ in range(24)],
            'max_completion_tokens': 128}


def post(service, headers, body):
    with TestClient(create_app(service)) as client:
        return client.post('/v1/chat/completions', headers=headers, json=body)


def test_a_short_noop_exact_native_body(harness):
    service, provider, headers = harness()
    body = short()
    response = post(service, headers, body)
    assert response.status_code == 200
    assert response.json()['strategy'] == 'NO_OP'
    assert provider.generated[0][0] == native(body)
    assert service.journal.records()[0]['forwarded_tokens'] == service.journal.records()[0]['original_tokens']


def test_b_exact_dedupe_requires_gates(harness):
    service, provider, headers = harness()
    response = post(service, headers, duplicate())
    assert response.status_code == 200
    assert response.json()['strategy'] == 'DEDUPLICATE'
    record = service.journal.records()[0]
    assert record['original_tokens'] - record['forwarded_tokens'] >= 2000
    assert record['quality'] == 'PASS'
    assert len(provider.generated[0][0]['contents'][-1]['parts'][0]['text']) < len(provider.counted[0]['contents'][-1]['parts'][0]['text'])


def test_c_negative_economics_noop(harness):
    service, provider, headers = harness()
    body = duplicate()
    body['retrieved_documents'] = body['retrieved_documents'][:2]
    response = post(service, headers, body)
    assert response.status_code == 200
    assert response.json()['strategy'] == 'NO_OP'
    assert provider.generated[0][0] == native(body)


def test_d_unknown_cache_noop(harness):
    service, provider, headers = harness()
    body = duplicate()
    body['retrieved_documents'] *= 3
    response = post(service, headers, body)
    assert response.status_code == 200
    assert response.json()['strategy'] == 'NO_OP'
    assert provider.generated[0][0] == native(body)


@pytest.mark.parametrize('flag,code', [('privacy_allowed', Code.PRIVACY), ('route_allowed', Code.ROUTE)])
def test_e_privacy_route_stop(harness, flag, code):
    service, provider, headers = harness()
    service.controls.set(**{flag: False})
    response = post(service, headers, short())
    assert response.status_code == 403
    assert response.json()['error']['code'] == code.value
    assert not provider.counted and not provider.generated


def test_f_worker_unavailable_noop(harness):
    service, provider, headers = harness(supervisor=FakeSupervisor(False))
    body = duplicate()
    response = post(service, headers, body)
    assert response.status_code == 200
    assert response.json()['strategy'] == 'NO_OP'
    assert provider.generated[0][0] == native(body)


def test_g_503_records_breaker_without_retry(harness):
    service, provider, headers = harness(provider=FakeProvider(error=503))
    response = post(service, headers, short())
    assert response.status_code == 502
    assert response.json()['error']['code'] == Code.UPSTREAM.value
    assert len(provider.counted) == 1
    assert not provider.generated
    assert service.breaker.consecutive == 1


def test_h_unicode_roundtrip_and_no_secret_telemetry(harness):
    service, provider, headers = harness()
    body = short('नमस्ते 🌍 only 50, never 500. ' + SECRET)
    response = post(service, headers, body)
    assert response.status_code == 200
    assert 'नमस्ते 🌍' in provider.generated[0][0]['contents'][0]['parts'][0]['text']
    assert SECRET not in (service.journal.path.read_text(encoding='utf-8'))
    assert 'नमस्ते' not in (service.journal.path.read_text(encoding='utf-8'))


def test_i_schema_and_tools_preserved(harness):
    service, provider, headers = harness()
    body = short('What is the status?')
    body['tools'] = [{'type': 'function', 'function': {'name': 'lookup',
        'description': 'Lookup status', 'parameters': {'type': 'object', 'properties': {'id': {'type': 'string'}}}}}]
    body['response_format'] = {'type': 'json_schema', 'json_schema': {'schema': {
        'type': 'object', 'properties': {'status': {'type': 'string'}}}}}
    response = post(service, headers, body)
    assert response.status_code == 200
    assert response.json()['strategy'] == 'NO_OP'
    assert provider.generated[0][0]['tools'][0]['functionDeclarations'][0] == body['tools'][0]['function']
    assert provider.generated[0][0]['generationConfig']['responseJsonSchema'] == body['response_format']['json_schema']['schema']


def test_default_live_off(harness):
    service, provider, headers = harness(live=False)
    with TestClient(create_app(service)) as client:
        health = client.get('/health/ready')
        dashboard = client.get('/')
        metadata = client.get('/beta/metadata', headers=headers)
        response = client.post('/v1/chat/completions', headers=headers, json=short())
    assert health.status_code == 200 and health.json()['live_approved'] is False
    assert dashboard.status_code == 200 and 'derived request metadata' in dashboard.text
    assert metadata.status_code == 200
    assert response.status_code == 403
    assert not provider.counted and not provider.generated


def test_shutdown_and_bypass_privacy(harness):
    service, provider, headers = harness()
    service.controls.set(shutdown=True)
    response = post(service, headers, short())
    assert response.status_code == 503
    assert not provider.counted


def test_malformed_fails_before_provider(harness):
    service, provider, headers = harness()
    with TestClient(create_app(service)) as client:
        response = client.post('/v1/chat/completions', headers=headers,
            content=b'{"model":"gemini-3.8-flash","messages":[],"messages":[]}')
    assert response.status_code == 400
    assert not provider.counted


def test_streaming_unicode_event_is_complete(harness):
    service, provider, headers = harness()
    body = short('नमस्ते 🌍')
    body['stream'] = True
    response = post(service, headers, body)
    assert response.status_code == 200
    assert response.content.endswith(b'data: [DONE]\n\n')
    assert 'owner answer' in response.text
    assert provider.generated[0] == (native(body), True)


def test_supervised_owner_worker_is_fixed_and_ready():
    worker = OwnerSupervisor()
    try:
        worker.startup(warm_workers=1, timeout_seconds=20)
        assert worker.ready()
        docs = [{'source': 'x', 'content': 'fifty'}, {'source': 'x', 'content': 'fifty'}]
        result = worker.call(PluginSpec(module='siriusx_beta3.worker', function='transform'),
                             {'documents': docs}, timeout_ms=500)
        assert result.success
        assert result.value['removed_indices'] == [1]
        with pytest.raises(ValueError, match='OWNER_CALLBACK_FORBIDDEN'):
            worker.call(PluginSpec(module='siriusx_beta2_stage7.live_worker', function='transform'),
                        {'index': 2}, timeout_ms=500)
    finally:
        worker.close()
