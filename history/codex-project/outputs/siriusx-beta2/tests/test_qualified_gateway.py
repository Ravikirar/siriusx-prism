"""Offline route tests for the packaged Stage 7 deterministic dedupe path."""
import asyncio
import json
from dataclasses import replace
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
from siriusx_beta2 import fixtures
from siriusx_beta2.app import create_app
from siriusx_beta2.errors import BetaError, Code
from siriusx_beta2.provider import GeminiProvider
from siriusx_beta2.qualified_service import QualifiedBetaService
from siriusx_beta2_stage7 import (
    economics_correction,
    live_worker,
    native_protocol,
    prism_gemini38_profile,
)
from siriusx_beta2_stage7.live_policy import LiveReadySupervisor
from siriusx_optimizer.plugins import PluginSpec

COUNTS = {"before": 3248, "after": 1108}


class MockProvider:
    def __init__(self, original, candidate, *, failure=None):
        self.original, self.candidate, self.failure = original, candidate, failure
        self.sent = []

    async def count(self, native, key):
        self.sent.append(("COUNT", native))
        return COUNTS["before"] if native == self.original else COUNTS["after"]

    async def generate(self, native, key, stream):
        self.sent.append(("GENERATE", native))
        if self.failure:
            raise BetaError(Code.UPSTREAM, 502, provider_status=self.failure)
        count = COUNTS["before"] if native == self.original else COUNTS["after"]
        usage = {"promptTokenCount": count, "cachedContentTokenCount": 0,
                 "candidatesTokenCount": 50, "thoughtsTokenCount": 0,
                 "totalTokenCount": count + 50}
        return json.dumps(fixtures.EXPECTED, ensure_ascii=False), usage, "gemini-3.8-flash", 4.0, 20.0

    async def close(self):
        return None


class MockSupervisor:
    def __init__(self, *, ready=True, quality="PASS"):
        self.available, self.quality = ready, quality

    def ready(self):
        return self.available

    def call(self, spec, value, **kwargs):
        assert (spec.module, spec.function) == ("siriusx_beta2_stage7.live_worker", "transform")
        result = live_worker.transform(value)
        if self.quality != "PASS":
            result["quality"] = self.quality
        return SimpleNamespace(success=True, value=result)

    def close(self):
        return None


@pytest.fixture
def gateway(tmp_path):
    original, candidate = QualifiedBetaService._candidate(5)
    provider = MockProvider(original, candidate)
    supervisor = MockSupervisor()
    service = QualifiedBetaService(tmp_path, provider=provider,
                                   supervisor=supervisor, provider_key="TEST_DATA_KEY")
    service.parent_ledger.check = lambda: None
    service.controls.set(live_approved=True)
    client, token = str(uuid4()), "A" * 43
    service.auth.enroll(client, token, ("SYN-05",))
    return service, provider, supervisor, f"Bearer {client}.{token}"


async def request(gateway, *, stream=False, bypass=False):
    service, _, _, auth = gateway
    headers = {"Authorization": auth}
    if bypass:
        headers["X-SiriusX-Bypass"] = "true"
    transport = httpx.ASGITransport(app=create_app(service))
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        return await client.post("/v1/chat/completions", headers=headers,
                                 json={"case": "SYN-05", "stream": stream})


def test_eligible_request_uses_qualified_dedupe(gateway):
    response = asyncio.run(request(gateway))
    service, provider, _, _ = gateway
    assert response.status_code == 200
    assert provider.sent[-1] == ("GENERATE", provider.candidate)
    assert service.journal.records()[-1]["strategy"] == "DEDUPLICATE"


def test_unknown_cache_no_op(gateway):
    COUNTS["before"] = 4096
    try:
        response = asyncio.run(request(gateway))
        assert response.status_code == 200
        assert gateway[1].sent[-1] == ("GENERATE", gateway[1].original)
        assert gateway[0].journal.records()[-1]["strategy"] == "NO_OP"
    finally:
        COUNTS["before"] = 3248


def test_unavailable_worker_no_op(gateway):
    gateway[2].available = False
    response = asyncio.run(request(gateway))
    assert response.status_code == 200
    assert gateway[1].sent[-1] == ("GENERATE", gateway[1].original)


def test_privacy_stop_never_dispatches(gateway):
    gateway[0].controls.set(privacy_allowed=False)
    response = asyncio.run(request(gateway))
    assert response.status_code == 403
    assert gateway[1].sent == []


def test_forbidden_route_never_dispatches(gateway):
    gateway[0].controls.set(route_allowed=False)
    response = asyncio.run(request(gateway))
    assert response.status_code == 403
    assert gateway[1].sent == []


def test_changed_qualified_body_refuses_old_receipt(gateway, monkeypatch):
    from siriusx_beta2_stage7 import beta_tranche
    original_candidate = beta_tranche.candidate
    def changed_candidate(index, cohort):
        ratio, style, value = original_candidate(index, cohort)
        value['messages'][-1]['content'] += ' changed'
        return ratio, style, value
    monkeypatch.setattr(beta_tranche, 'candidate', changed_candidate)
    response = asyncio.run(request(gateway))
    assert response.status_code == 500
    assert gateway[1].sent == []


def test_negative_economics_no_op(gateway, monkeypatch):
    original_quote = economics_correction.quote
    def expensive_quote(*args, **kwargs):
        kwargs['config'] = replace(economics_correction.LIMITS,
                                   execution_request_fee_usd='0.01')
        result = original_quote(*args, **kwargs)
        assert float(result['modelled_net_usd']) < 0
        return result
    monkeypatch.setattr(economics_correction, 'quote', expensive_quote)
    response = asyncio.run(request(gateway))
    assert response.status_code == 200
    assert gateway[1].sent[-1] == ("GENERATE", gateway[1].original)
    assert gateway[0].journal.records()[-1]['strategy'] == 'NO_OP'


def test_integrity_failure_raw_only_on_allowed_route(gateway):
    gateway[2].quality = "FAIL"
    response = asyncio.run(request(gateway))
    assert response.status_code == 200
    assert gateway[1].sent[-1] == ("GENERATE", gateway[1].original)
    assert gateway[0].journal.records()[-1]["fallback_action"] == "RAW_FORWARD"


def test_provider_503_updates_circuit_without_retry(gateway):
    gateway[1].failure = 503
    response = asyncio.run(request(gateway))
    assert response.status_code == 502
    assert sum(kind == "GENERATE" for kind, _ in gateway[1].sent) == 1
    assert gateway[0].breaker.consecutive == 1
    assert gateway[0].controls.read()["shutdown"] is False


def test_unexpected_cached_usage_stops_qualified_path(gateway):
    service, provider, _, _ = gateway
    generate = provider.generate
    async def unexpected_cache(native, key, stream):
        text, usage, model, ttft, latency = await generate(native, key, stream)
        usage['cachedContentTokenCount'] = 1
        return text, usage, model, ttft, latency
    provider.generate = unexpected_cache
    response = asyncio.run(request(gateway))
    assert response.status_code == 502
    assert service.controls.read()['shutdown'] is True
    assert service.journal.records()[-1]['strategy'] == 'STOP'
    assert sum(kind == 'GENERATE' for kind, _ in provider.sent) == 1


def test_qualified_worker_remains_process_isolated():
    worker = LiveReadySupervisor()
    try:
        worker.startup(warm_workers=1, timeout_seconds=15)
        assert worker.ready()
        result = worker.call(PluginSpec(module="siriusx_beta2_stage7.live_worker",
                                        function="transform"), {"index": 5}, timeout_ms=2000)
        assert result.success and result.value["quality"] == "PASS"
        assert worker.stats()["callbacks_started"] == 0
    finally:
        worker.close()


def test_two_ready_one_shot_workers_preserve_final_capacity_gate():
    worker = LiveReadySupervisor()
    try:
        worker.startup(warm_workers=2, timeout_seconds=15)
        result = worker.call(PluginSpec(module='siriusx_beta2_stage7.live_worker',
                                        function='transform'), {'index': 5}, timeout_ms=2000)
        assert result.success and result.value['quality'] == 'PASS'
        assert worker.ready()
        assert worker.stats()['callbacks_started'] == 0
    finally:
        worker.close()


def test_health_and_rollback(gateway):
    service, provider, _, _ = gateway
    async def health():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=create_app(service)),
                                     base_url="http://test") as client:
            return await client.get("/health/ready")
    assert asyncio.run(health()).status_code == 200
    service.controls.set(optimization_enabled=False)
    assert asyncio.run(request(gateway)).status_code == 200
    assert provider.sent[-1] == ("GENERATE", provider.original)


def test_circuit_opens_after_four_provider_failures(gateway):
    service, provider, _, _ = gateway
    provider.failure = 503
    for _ in range(4):
        assert asyncio.run(request(gateway)).status_code == 502
    assert service.breaker.open
    assert service.controls.read()["shutdown"]
    assert sum(kind == "GENERATE" for kind, _ in provider.sent) == 4


def test_privacy_revocation_after_count_blocks_generation(gateway):
    service, provider, _, _ = gateway
    original_count = provider.count
    async def revoking_count(native, key):
        result = await original_count(native, key)
        service.controls.set(privacy_allowed=False)
        return result
    provider.count = revoking_count
    assert asyncio.run(request(gateway)).status_code == 403
    assert all(kind != "GENERATE" for kind, _ in provider.sent)


def test_streaming_preserves_unicode(gateway):
    response = asyncio.run(request(gateway, stream=True))
    assert response.status_code == 200
    assert "नमस्ते🌍" in response.text
    assert response.text.endswith("data: [DONE]\n\n")


def test_native_provider_adapter_preserves_body_and_model(gateway):
    service, expected, _, _ = gateway
    observed = []
    def handler(request):
        assert request.url.host == 'generativelanguage.googleapis.com'
        assert 'gemini-3.8-flash' in request.url.path
        body = json.loads(request.content)
        if request.url.path.endswith(':countTokens'):
            native = body['generateContentRequest']
            assert native['model'] == 'models/gemini-3.8-flash'
            native = {k: v for k, v in native.items() if k != 'model'}
            observed.append(('COUNT', native))
            count = COUNTS['before'] if native == expected.original else COUNTS['after']
            return httpx.Response(200, json={'totalTokens': count})
        observed.append(('GENERATE', body))
        count = COUNTS['before'] if body == expected.original else COUNTS['after']
        text = json.dumps(fixtures.EXPECTED, ensure_ascii=False)
        return httpx.Response(200, json={'modelVersion': 'gemini-3.8-flash',
            'usageMetadata': {'promptTokenCount': count, 'cachedContentTokenCount': 0,
                              'candidatesTokenCount': 50, 'thoughtsTokenCount': 0,
                              'totalTokenCount': count + 50},
            'candidates': [{'index': 0, 'finishReason': 'STOP',
                            'content': {'parts': [{'text': text}]}}]})
    service.provider = GeminiProvider(service.config, transport=httpx.MockTransport(handler),
        base=prism_gemini38_profile.BASE, protocol=native_protocol)
    try:
        response = asyncio.run(request(gateway))
        assert response.status_code == 200
        assert observed[-1] == ('GENERATE', expected.candidate)
        assert service.journal.records()[-1]['strategy'] == 'DEDUPLICATE'
    finally:
        asyncio.run(service.provider.close())
