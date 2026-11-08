import json
import threading
from datetime import date, datetime, timezone
from pathlib import Path

import httpx
import pytest

from siriusx_prism import engine as engine_mod
from siriusx_prism.keys import KeyStore
from siriusx_prism.ledger import Ledger
from siriusx_prism.settings import SettingsStore


def tokens(body) -> int:
    """Deterministic stand-in for native counting: ~4 characters per token."""
    text = json.dumps(body, ensure_ascii=False, sort_keys=True)
    return max(1, len(text) // 4)


class FakeProviders:
    """Mock Gemini + Inception endpoints. Records every request it receives."""

    def __init__(self):
        self.calls = []
        self.generate_status = 200
        self.count_status = 200
        self.finish = "STOP"
        self.prompt_offset = 0
        self.inception_status = 200
        self.inception_payload = None
        self.cached = None

    def __call__(self, request: httpx.Request):
        url = str(request.url)
        body = json.loads(request.content) if request.content else None
        self.calls.append((url, body, dict(request.headers)))
        if "generativelanguage" in url and url.endswith(":countTokens"):
            if self.count_status != 200:
                return httpx.Response(self.count_status, json={"error": {"status": "X"}})
            inner = dict(body["generateContentRequest"])
            inner.pop("model")
            return httpx.Response(200, json={"totalTokens": tokens(inner)})
        if "generativelanguage" in url and url.endswith(":generateContent"):
            if self.generate_status != 200:
                return httpx.Response(self.generate_status, json={"error": {"status": "X"}})
            model = url.rsplit("/", 1)[1].split(":")[0]
            prompt = tokens(body) + self.prompt_offset
            usage = {"promptTokenCount": prompt, "candidatesTokenCount": 7, "thoughtsTokenCount": 3,
                     "totalTokenCount": prompt + 10}
            if self.cached is not None:
                usage["cachedContentTokenCount"] = self.cached
            return httpx.Response(200, json={
                "modelVersion": model,
                "candidates": [{"index": 0, "finishReason": self.finish,
                                "content": {"parts": [{"text": "thinking", "thought": True},
                                                      {"text": "Answer text."}]}}],
                "usageMetadata": usage})
        if "inceptionlabs" in url:
            if self.inception_status != 200:
                return httpx.Response(self.inception_status, json={"error": "x"})
            if self.inception_payload is not None:
                return httpx.Response(200, json=self.inception_payload)
            return httpx.Response(200, json={
                "id": "x", "object": "chat.completion", "model": body["model"],
                "choices": [{"index": 0, "finish_reason": "stop",
                             "message": {"role": "assistant", "content": "Mercury says hi."}}],
                "usage": {"prompt_tokens": 20, "completion_tokens": 5, "total_tokens": 25}})
        return httpx.Response(404)


class MemoryVault:
    def __init__(self):
        self.store = {}

    def get_password(self, service, user):
        return self.store.get((service, user))

    def set_password(self, service, user, value):
        self.store[(service, user)] = value

    def delete_password(self, service, user):
        self.store.pop((service, user), None)


@pytest.fixture
def fake():
    return FakeProviders()


@pytest.fixture(scope="session")
def supervisor():
    from siriusx_prism.optimizer import ReadyOnlySupervisor
    value = ReadyOnlySupervisor()
    assert value.warm()
    yield value
    value.close()


@pytest.fixture
def make_engine(tmp_path, fake, supervisor):
    def build(**kwargs):
        settings = SettingsStore(tmp_path)
        keys = KeyStore(backend=MemoryVault())
        keys.set("GEMINI", "TEST-GEMINI-KEY-1234", remember=False)
        keys.set("INCEPTION", "TEST-INCEPTION-KEY-9876", remember=False)
        ledger = Ledger(tmp_path)
        session = httpx.Client(transport=httpx.MockTransport(fake))
        engine = engine_mod.Engine(settings_store=settings, keys=keys, ledger=ledger, session=session,
                                   supervisor=kwargs.pop("supervisor", supervisor),
                                   today=lambda: date(2026, 11, 8))
        return engine
    return build


def duplicate_documents(copies=5):
    unit = ("Quarterly policy excerpt. Preserve 50, not 500. Never exclude नमस्ते. "
            + "evidence " * 235)
    return [{"source": "policy.txt", "content": unit} for _ in range(copies)] + [
        {"source": "notes.txt", "content": "Distinct note about the request."}]
