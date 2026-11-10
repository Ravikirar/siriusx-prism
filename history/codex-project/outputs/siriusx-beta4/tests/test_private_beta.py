"""Offline reproduction and focused closure tests for the three Stage 10 P1s."""
import json
from decimal import Decimal
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from siriusx_beta2.errors import BetaError, Code
from siriusx_beta3.service import OwnerService
from siriusx_beta4.app import create_app
from siriusx_beta4.ops import MetadataJournal, event, reconcile, summary
from siriusx_beta4.ops_cli import main as ops_main
from siriusx_beta4.service import PrivateBetaService

MODEL = 'gemini-3.8-flash'
SECRET = 'synthetic-private-beta-secret-never-persist'
BODY = {'model': MODEL, 'messages': [{'role': 'user', 'content': 'Explain this briefly.'}],
        'temperature': 0, 'max_completion_tokens': 32, 'stream': False}


class Provider:
    def __init__(self, *, error=None):
        self.error = error
        self.counted = 0
        self.generated = 0

    async def close(self):
        pass

    async def count(self, body, _key):
        self.counted += 1
        return max(1, len(json.dumps(body).encode()) // 4)

    async def generate(self, body, _key, _stream):
        self.generated += 1
        if self.error:
            raise BetaError(Code.UPSTREAM, 502, provider_status=self.error)
        count = max(1, len(json.dumps(body).encode()) // 4)
        return ('safe answer', {'promptTokenCount': count, 'cachedContentTokenCount': None,
            'candidatesTokenCount': 2, 'thoughtsTokenCount': 3,
            'totalTokenCount': count + 5}, MODEL, None, 5.0)


class NoWorker:
    def ready(self):
        return False

    def close(self):
        pass


def configured(tmp_path, *, provider=None):
    clients = (str(uuid4()), str(uuid4()))
    provider = provider or Provider()
    service = PrivateBetaService(tmp_path, client_ids=clients, provider=provider,
        supervisor=NoWorker(), provider_key=SECRET)
    service.controls.set(live_approved=True, optimization_enabled=False)
    tokens = ('A' * 48, 'B' * 48)
    for client, token in zip(clients, tokens):
        service.auth.enroll(client, token, ['SYN-02'])
    headers = tuple({'Authorization': f'Bearer {client}.{token}'} for client, token in zip(clients, tokens))
    return service, provider, clients, headers


def test_beta3_second_enrolled_client_is_denied_reproduces_gap(tmp_path):
    owner, second = str(uuid4()), str(uuid4())
    service = OwnerService(tmp_path, owner_client_id=owner, provider=Provider(),
        supervisor=NoWorker(), provider_key=SECRET)
    for client, token in ((owner, 'A' * 48), (second, 'B' * 48)):
        service.auth.enroll(client, token, ['SYN-02'])
    service.controls.set(live_approved=True)
    with pytest.raises(BetaError) as raised:
        service._guard(second)
    assert raised.value.code is Code.AUTH_REQUIRED


def test_tenants_are_isolated_and_global_ledger_not_exposed(tmp_path):
    service, provider, clients, headers = configured(tmp_path)
    with TestClient(create_app(service)) as app:
        assert app.post('/v1/chat/completions', headers=headers[0], json=BODY).status_code == 200
        assert app.post('/v1/chat/completions', headers=headers[1], json=BODY).status_code == 200
        a = app.get('/beta/metadata', headers=headers[0]).json()
        b = app.get('/beta/metadata', headers=headers[1]).json()
        assert app.get('/beta/metadata', headers={'Authorization': headers[0]['Authorization'][:-1] + 'X'}).status_code == 401
    assert provider.generated == 2
    assert 'spend' not in a and 'spend' not in b
    assert len(a['records']) == len(b['records']) == 1
    assert len(a['billing']) == len(b['billing']) == 1
    assert len(a['events']) == len(b['events']) == 1
    assert {row['client_id'] for group in (a, b) for rows in (group['records'], group['billing'], group['events']) for row in rows} == set(clients)
    assert all(row['client_id'] == clients[0] for rows in (a['records'], a['billing'], a['events']) for row in rows)
    assert all(row['client_id'] == clients[1] for rows in (b['records'], b['billing'], b['events']) for row in rows)
    assert SECRET not in service.journal.path.read_text()
    assert SECRET not in service.billing_journal.path.read_text()
    assert SECRET not in service.ops_journal.path.read_text()


def test_rate_limit_is_per_client(tmp_path):
    service, provider, _clients, headers = configured(tmp_path)
    with TestClient(create_app(service)) as app:
        a_statuses = [app.post('/v1/chat/completions', headers=headers[0], json=BODY).status_code for _ in range(5)]
        b_status = app.post('/v1/chat/completions', headers=headers[1], json=BODY).status_code
    assert a_statuses == [200, 200, 200, 200, 429]
    assert b_status == 200
    assert provider.generated == 5


def test_non_allowlisted_enrolled_client_still_denied(tmp_path):
    service, provider, _clients, _headers = configured(tmp_path)
    intruder = str(uuid4())
    token = 'C' * 48
    service.auth.enroll(intruder, token, ['SYN-02'])
    with TestClient(create_app(service)) as app:
        response = app.post('/v1/chat/completions',
            headers={'Authorization': f'Bearer {intruder}.{token}'}, json=BODY)
    assert response.status_code == 401
    assert provider.counted == provider.generated == 0


def test_billing_includes_reasoning_and_reconciles_only_complete_usage(tmp_path):
    service, _provider, _clients, headers = configured(tmp_path)
    with TestClient(create_app(service)) as app:
        response = app.post('/v1/chat/completions', headers=headers[0], json=BODY)
    assert response.status_code == 200
    billing = service.billing_journal.records()
    events = service.ops_journal.records()
    assert billing[0]['reasoning_tokens'] == 3
    count = billing[0]['prompt_tokens']
    expected = (Decimal(count) * Decimal('0.75') + Decimal(5) * Decimal('3.75')) / Decimal(1000000)
    assert Decimal(billing[0]['estimated_provider_cost_usd']) == expected
    day = billing[0]['timestamp_bucket'][:10]
    invoice = {'provider': 'GEMINI', 'model': MODEL, 'day': day, 'currency': 'USD',
               'billed_usd': str(expected)}
    assert reconcile(billing, events, invoice)['status'] == 'MATCH'
    assert reconcile(billing, events, {**invoice, 'billed_usd': '1.00'})['status'] == 'VARIANCE'
    assert reconcile([], [], {**invoice, 'billed_usd': '0'})['status'] == 'INCOMPLETE_USAGE'
    extra_failure = event(str(uuid4()), billing[0]['client_id'], http_status=504,
                          reason_code=Code.TIMEOUT.value)
    assert reconcile(billing, events + [extra_failure], invoice)['status'] == 'INCOMPLETE_USAGE'
    assert summary(service.journal.records(), events, billing)['billing_coverage'] is True


def test_provider_failure_has_metadata_event_but_no_billing_claim(tmp_path):
    service, provider, _clients, headers = configured(tmp_path, provider=Provider(error=503))
    with TestClient(create_app(service)) as app:
        response = app.post('/v1/chat/completions', headers=headers[0], json=BODY)
    assert response.status_code == 502
    assert provider.generated == 1
    assert service.billing_journal.records() == []
    assert service.ops_journal.records()[0]['reason_code'] == Code.UPSTREAM.value
    assert summary([], service.ops_journal.records(), [])['provider_failures'] == 1
    assert SECRET not in service.ops_journal.path.read_text()


def test_metadata_schema_rejects_sensitive_fields_without_echo(tmp_path):
    journal = MetadataJournal(tmp_path / 'ops.jsonl', billing=False)
    item = event(str(uuid4()), str(uuid4()), http_status=200, reason_code=Code.ACCEPTED.value)
    item['prompt'] = SECRET
    with pytest.raises(ValueError) as raised:
        journal.write(item)
    assert str(raised.value) == 'BETA4_METADATA_REJECTED'
    assert not journal.path.exists()


def test_local_operator_report_is_metadata_only(tmp_path, capsys):
    service, _provider, _clients, headers = configured(tmp_path)
    with TestClient(create_app(service)) as app:
        assert app.post('/v1/chat/completions', headers=headers[0], json=BODY).status_code == 200
    billing = service.billing_journal.records()[0]
    invoice = {'provider': 'GEMINI', 'model': MODEL,
               'day': billing['timestamp_bucket'][:10], 'currency': 'USD',
               'billed_usd': billing['estimated_provider_cost_usd']}
    invoice_path = tmp_path / 'invoice.json'
    invoice_path.write_text(json.dumps(invoice), encoding='utf-8')
    assert ops_main(['--state', str(tmp_path), '--invoice', str(invoice_path)]) == 0
    output = capsys.readouterr().out
    result = json.loads(output)
    assert result['reconciliation']['status'] == 'MATCH'
    assert result['metrics']['completed'] == 1
    assert result['metrics']['cache_state_distribution']['CACHE_INELIGIBLE'] == 1
    assert SECRET not in output and BODY['messages'][0]['content'] not in output
