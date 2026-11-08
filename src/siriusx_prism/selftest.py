"""Offline self-test of the packaged app: mock providers only, no network,
temporary data folder. Exercises the real supervised optimizer worker."""
import json
import sys
import tempfile
from datetime import date
from decimal import Decimal
from pathlib import Path

import httpx

from .engine import Engine
from .errors import Code, PrismError
from .keys import KeyStore
from .ledger import Ledger
from .optimizer import ReadyOnlySupervisor
from .settings import SettingsStore

FAKE_GEMINI = "OFFLINE-FIXTURE-GEMINI-0000"
FAKE_INCEPTION = "OFFLINE-FIXTURE-INCEPTION-0000"


def _tokens(body):
    return max(1, len(json.dumps(body, ensure_ascii=False, sort_keys=True)) // 4)


def _transport(request: httpx.Request):
    url = str(request.url)
    body = json.loads(request.content)
    if url.endswith(":countTokens"):
        inner = dict(body["generateContentRequest"])
        inner.pop("model")
        return httpx.Response(200, json={"totalTokens": _tokens(inner)})
    if url.endswith(":generateContent"):
        prompt = _tokens(body)
        return httpx.Response(200, json={"modelVersion": url.rsplit("/", 1)[1].split(":")[0],
            "candidates": [{"index": 0, "finishReason": "STOP", "content": {"parts": [{"text": "Offline answer."}]}}],
            "usageMetadata": {"promptTokenCount": prompt, "candidatesTokenCount": 3, "totalTokenCount": prompt + 3}})
    if "inceptionlabs" in url:
        return httpx.Response(200, json={"model": body["model"], "choices": [{"index": 0, "finish_reason": "stop",
            "message": {"role": "assistant", "content": "Offline answer."}}],
            "usage": {"prompt_tokens": 9, "completion_tokens": 3, "total_tokens": 12}})
    return httpx.Response(404)


class _Vault:
    def __init__(self):
        self.data = {}

    def get_password(self, s, u):
        return self.data.get((s, u))

    def set_password(self, s, u, v):
        self.data[(s, u)] = v

    def delete_password(self, s, u):
        self.data.pop((s, u), None)


def main() -> int:
    supervisor = ReadyOnlySupervisor()
    try:
        with tempfile.TemporaryDirectory(prefix="siriusx-prism-selftest-", ignore_cleanup_errors=True) as folder:
            root = Path(folder)
            keys = KeyStore(backend=_Vault())
            keys.set("GEMINI", FAKE_GEMINI, remember=False)
            keys.set("INCEPTION", FAKE_INCEPTION, remember=False)
            assert supervisor.warm(), "WORKER_NOT_READY"
            engine = Engine(settings_store=SettingsStore(root), keys=keys, ledger=Ledger(root),
                            session=httpx.Client(transport=httpx.MockTransport(_transport)),
                            supervisor=supervisor, today=lambda: date(2026, 11, 8))
            unit = "Invoice date 2026-09-27. Preserve 50, not 500. Never exclude नमस्ते. " + "alpha " * 330
            docs = [{"source": "example", "content": unit} for _ in range(5)]
            result = engine.send({"provider": "GEMINI", "model": "gemini-3.8-flash",
                                  "prompt": "Summarize evidence.", "documents": docs})
            assert result["strategy"] == "DEDUPLICATE", result["reason"]
            assert Decimal(result["net_saving_usd"]) > 0
            plain = engine.send({"provider": "GEMINI", "prompt": "Hello"})
            assert plain["strategy"] == "NO_OP"
            mercury = engine.send({"provider": "INCEPTION", "model": "mercury-2.5", "prompt": "Hello"})
            assert mercury["strategy"] == "NO_OP" and mercury["text"] == "Offline answer."
            try:
                engine.send({"provider": "OTHER", "prompt": "x"})
            except PrismError as error:
                assert error.code is Code.MODEL_UNSUPPORTED
            else:
                raise AssertionError("UNSUPPORTED_PROVIDER_ACCEPTED")
            for path in root.rglob("*"):
                if path.is_file():
                    data = path.read_bytes()
                    assert FAKE_GEMINI.encode() not in data and FAKE_INCEPTION.encode() not in data
                    assert b"Summarize evidence" not in data
            engine.session.close()
    finally:
        supervisor.close()
    print("SIRIUSX_PRISM_SELF_TEST_PASS", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
