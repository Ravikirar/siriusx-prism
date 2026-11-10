"""Only local synthetic Mercury fixtures. No real provider, credential or network."""
import asyncio
import json
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient
from siriusx_beta2.errors import BetaError, Code
from siriusx_beta6.adapter import MODEL
from siriusx_beta8.app import create_app
from siriusx_beta8.diagnostics import DiagnosticJournal
from siriusx_beta8.provider import InceptionOwnerProvider
from siriusx_beta8.response import ResponseValidationError, normalize
from siriusx_beta8.service import InceptionOwnerService

SECRET = 'SYNTHETIC_PRIVATE_गुप्त_秘密'
OWNER = {'model': MODEL, 'messages': [{'role': 'user', 'content': SECRET}],
         'max_completion_tokens': 32}


def fixture(**changes):
    # Adapted from staging-inception-rc1/tests/test_staging.py:response().
    # The owner route requires an explicit final stop and disallows tool calls.
    value = {'id': 'chatcmpl-test-data', 'object': 'chat.completion', 'model': MODEL,
        'choices': [{'index': 0, 'message': {'role': 'assistant',
            'content': 'A safe synthetic reply.', 'tool_calls': []},
            'finish_reason': 'stop'}],
        'usage': {'prompt_tokens': 50, 'completion_tokens': 5, 'total_tokens': 55,
            'prompt_tokens_details': {'cached_tokens': 0}}}
    return value | changes


class Exchange:
    def __init__(self, body):
        self.response = httpx.Response(200, content=body)
        self.closed = False

    async def aclose(self):
        self.closed = True
        await self.response.aclose()


async def parse_wire(body):
    provider = InceptionOwnerProvider()
    exchange = Exchange(body)

    async def open_local(_route, _wire, _auth, *, stream):
        assert stream is False
        return exchange

    provider.http.open = open_local
    try:
        return await provider.generate(OWNER, 'synthetic-only')
    finally:
        assert exchange.closed
        await provider.close()


def test_staging_fixture_and_canonical_usage():
    result = asyncio.run(parse_wire(json.dumps(fixture()).encode()))
    assert result[:3] == ('A safe synthetic reply.',
        {'prompt_tokens': 50, 'completion_tokens': 5, 'total_tokens': 55,
         'prompt_tokens_details': {'cached_tokens': 0}}, MODEL)


def test_official_mercury_flat_usage_example():
    # Inception's published chat-completion example, reduced to TEST DATA.
    value = fixture(usage={'prompt_tokens': 12, 'completion_tokens': 8,
        'total_tokens': 20, 'reasoning_tokens': 0, 'cached_input_tokens': 0})
    _content, usage, _model = normalize(value)
    assert usage == {'prompt_tokens': 12, 'completion_tokens': 8,
        'total_tokens': 20, 'prompt_tokens_details': {'cached_tokens': 0},
        'completion_tokens_details': {'reasoning_tokens': 0}}


def test_optional_usage_nullable_fields_and_provider_extras():
    value = fixture(usage=None, provider_private={SECRET: {'ignored': True}})
    value['choices'][0]['message'].update({'reasoning_content': SECRET,
        'refusal': None, 'function_call': None, 'tool_calls': None})
    content, usage, model = normalize(value)
    assert content == 'A safe synthetic reply.' and usage is None and model == MODEL
    value.pop('usage')
    assert normalize(value)[1] is None


def test_flat_and_nested_usage_normalization_and_disagreement():
    value = fixture()
    value['usage'].update({'cached_input_tokens': 0, 'reasoning_tokens': 2,
        'completion_tokens_details': {'reasoning_tokens': 2}, 'vendor_detail': SECRET})
    _text, usage, _model = normalize(value)
    assert usage['completion_tokens_details'] == {'reasoning_tokens': 2}
    assert SECRET not in json.dumps(usage)
    value['usage']['cached_input_tokens'] = 1
    with pytest.raises(ResponseValidationError) as error:
        normalize(value)
    assert error.value.diagnostic.path == 'usage.prompt_tokens_details.cached_tokens'


@pytest.mark.parametrize('changed,path', [
    ({'choices': []}, 'choices'),
    ({'choices': [None]}, 'choices[0]'),
    ({'choices': [{'message': {'role': 'assistant', 'content': []},
        'finish_reason': 'stop'}]}, 'choices[0].message.content'),
    ({'choices': [{'message': {'role': 'assistant', 'content': 'x'},
        'finish_reason': 'length'}]}, 'choices[0].finish_reason'),
    ({'usage': {'prompt_tokens': 1}}, 'usage.completion_tokens'),
    ({'usage': {'prompt_tokens': 50, 'completion_tokens': 5,
        'total_tokens': 500}}, 'usage.total_tokens'),
    ({'model': None}, 'model'),
    ({'choices': [{'message': {'role': 'user', 'content': 'x'},
        'finish_reason': 'stop'}]}, 'choices[0].message.role'),
])
def test_bad_shapes_fail_at_closed_paths(changed, path):
    with pytest.raises(ResponseValidationError) as error:
        normalize(fixture(**changed))
    assert error.value.diagnostic.path == path
    assert SECRET not in str(error.value) + json.dumps(error.value.diagnostic.as_record())


def test_tool_schema_and_nested_malicious_data_fail_closed():
    value = fixture()
    value['choices'][0]['message']['tool_calls'] = [{
        'id': 'call', 'function': {'name': 'f', 'arguments': SECRET}}]
    with pytest.raises(ResponseValidationError) as error:
        normalize(value)
    assert error.value.diagnostic.validation_code == 'UNSUPPORTED_TOOL_CALL'
    assert SECRET not in json.dumps(error.value.diagnostic.as_record())
    value = fixture()
    value['choices'][0]['message']['content'] = {'json': {'secret': SECRET}}
    with pytest.raises(ResponseValidationError) as error:
        normalize(value)
    assert error.value.diagnostic.path == 'choices[0].message.content'
    value = fixture(extra={})
    cursor = value['extra']
    for _ in range(19):
        cursor['next'] = {}
        cursor = cursor['next']
    with pytest.raises(ResponseValidationError) as error:
        normalize(value)
    assert error.value.diagnostic.expected_type == 'bounded_structure'


def test_invalid_wire_json_duplicate_members_and_nonfinite():
    for raw in (b'{', b'{"model":1,"model":2}', b'{"model":NaN}'):
        with pytest.raises(ResponseValidationError) as error:
            asyncio.run(parse_wire(raw))
        assert error.value.diagnostic.path == '$'
        assert error.value.diagnostic.observed_type == 'invalid_json'


def test_diagnostic_rejects_secret_fields_and_keeps_only_types(tmp_path):
    value = fixture()
    value[SECRET] = {'authorization': SECRET}
    value['choices'][0]['message']['content'] = [SECRET]
    with pytest.raises(ResponseValidationError) as error:
        normalize(value)
    journal = DiagnosticJournal(tmp_path / 'metadata.jsonl')
    journal.write(str(uuid4()), str(uuid4()), error.value.diagnostic)
    text = journal.path.read_text()
    assert SECRET not in text and 'authorization' not in text.lower()
    assert journal.records()[0]['path'] == 'choices[0].message.content'


class NoWorker:
    def ready(self):
        return False

    def close(self):
        pass


class FixtureProvider:
    def __init__(self, value):
        self.value = value
        self.calls = 0

    async def close(self):
        pass

    async def generate(self, _body, _key):
        self.calls += 1
        text, usage, model = normalize(self.value)
        return text, usage, model, 1.0


def owner_app(tmp_path, monkeypatch, value):
    from pathlib import Path
    root = Path(__file__).resolve().parents[3]
    monkeypatch.setenv('SIRIUSX_PARENT_LEDGER_PATH',
        str(root / 'outputs/STAGING_BUDGET_LEDGER.json'))
    client, token = str(uuid4()), 'A' * 48
    provider = FixtureProvider(value)
    service = InceptionOwnerService(tmp_path, client_ids=(client,), provider=provider,
        provider_key='synthetic-only', supervisor=NoWorker())
    service.auth.enroll(client, token, ['SYN-02'])
    service.controls.set(live_approved=True)
    return service, provider, {'Authorization': f'Bearer {client}.{token}'}


def test_valid_owner_response_parity_and_missing_usage(tmp_path, monkeypatch):
    for number, value in enumerate((fixture(), fixture(usage=None))):
        service, provider, headers = owner_app(tmp_path / str(number), monkeypatch, value)
        with TestClient(create_app(service)) as client:
            assert client.get('/health/ready').json()['version'] == '0.1.0-beta.8'
            response = client.post('/v1/chat/completions', json=OWNER, headers=headers)
            assert response.status_code == 200, response.text
            result = response.json()
            assert result['choices'][0]['message']['content'] == 'A safe synthetic reply.'
            assert result['choices'][0]['finish_reason'] == 'stop'
            assert result['model'] == MODEL and result['strategy'] == 'NO_OP'
            assert result['usage'] == normalize(value)[1] or result['usage'] == {}
            assert provider.calls == 1
        assert SECRET not in service.journal.path.read_text()


def test_owner_privacy_stop_and_schema_diagnostic_no_content(tmp_path, monkeypatch):
    value = fixture()
    value['choices'][0]['message']['content'] = [SECRET]
    service, provider, headers = owner_app(tmp_path, monkeypatch, value)
    service.controls.set(privacy_allowed=False)
    with TestClient(create_app(service)) as client:
        stopped = client.post('/v1/chat/completions', json=OWNER, headers=headers)
        assert stopped.status_code == 403 and provider.calls == 0
        service.controls.set(privacy_allowed=True)
        response = client.post('/v1/chat/completions', json=OWNER, headers=headers)
        assert response.status_code == 502 and provider.calls == 1
        assert response.json()['error']['code'] == Code.UPSTREAM.value
    diagnostics = service.validation_journal.records()
    assert len(diagnostics) == 1
    assert diagnostics[0]['path'] == 'choices[0].message.content'
    stored = ''.join(path.read_text() for path in (service.validation_journal.path,
        service.ops_journal.path))
    assert SECRET not in stored and 'Bearer ' not in stored


@pytest.mark.parametrize('change', [{'tools': [{'type': 'function',
    'function': {'name': 'f', 'parameters': {}}}]},
    {'response_format': {'type': 'json_object'}}])
def test_owner_tool_and_structured_output_requests_still_rejected(
        tmp_path, monkeypatch, change):
    service, provider, headers = owner_app(tmp_path, monkeypatch, fixture())
    with TestClient(create_app(service)) as client:
        response = client.post('/v1/chat/completions', json=OWNER | change, headers=headers)
    assert response.status_code == 400 and provider.calls == 0


def test_response_validation_error_keeps_upstream_classification():
    with pytest.raises(BetaError) as error:
        normalize({'model': MODEL, 'choices': []})
    assert error.value.code is Code.UPSTREAM and error.value.status == 502
