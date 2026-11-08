from decimal import Decimal

import pytest

from conftest import duplicate_documents
from siriusx_prism.errors import Code, PrismError


def send(engine, **extra):
    payload = {"provider": "GEMINI", "model": "gemini-3.8-flash", "prompt": "Summarize the evidence.",
               "documents": duplicate_documents()}
    payload.update(extra)
    return engine.send(payload)


def test_exact_duplicates_are_removed_when_every_gate_passes(make_engine, fake):
    engine = make_engine()
    result = send(engine)
    assert result["strategy"] == "DEDUPLICATE", result["reason"]
    assert result["removed_documents"] == 4
    assert result["original_tokens"] - result["forwarded_tokens"] >= 2000
    assert result["original_tokens"] <= 3300
    assert Decimal(result["net_saving_usd"]) > 0
    assert result["text"] == "Answer text."  # thought parts hidden
    generated = [body for url, body, _ in fake.calls if url.endswith(":generateContent")]
    text = generated[0]["contents"][0]["parts"][0]["text"]
    assert text.count("Quarterly policy excerpt") == 1
    assert "Distinct note" in text
    counts = [u for u, _, _ in fake.calls if u.endswith(":countTokens")]
    assert len(counts) == 2


def test_no_documents_is_sent_unchanged(make_engine):
    result = make_engine().send({"provider": "GEMINI", "prompt": "Hello"})
    assert result["strategy"] == "NO_OP" and result["reason"] == "NO_DOCUMENTS"


def test_large_request_keeps_cache_unknown_and_noop(make_engine):
    docs = duplicate_documents(copies=12)
    result = send(make_engine(), documents=docs)
    assert result["strategy"] == "NO_OP" and result["reason"] == "CACHE_UNKNOWN"


def test_small_duplicates_fail_the_saving_floor(make_engine):
    docs = [{"source": "a", "content": "short repeated line " * 5}] * 3
    result = send(make_engine(), documents=docs)
    assert result["strategy"] == "NO_OP" and result["reason"] == "TOO_SMALL"


def test_protected_documents_are_never_removed(make_engine):
    docs = [dict(d, protected=True) for d in duplicate_documents()]
    result = send(make_engine(), documents=docs)
    assert result["strategy"] == "NO_OP" and result["reason"] == "NO_DUPLICATES"


def test_optimization_off_in_settings(make_engine):
    engine = make_engine()
    engine.settings_store.update({"optimize": False})
    assert send(engine)["reason"] == "OFF"


def test_unqualified_model_is_passthrough(make_engine, fake):
    result = send(make_engine(), model="gemini-3.5-flash-lite")
    assert result["strategy"] == "NO_OP" and result["reason"] == "NOT_QUALIFIED"
    generated = [b for u, b, _ in fake.calls if u.endswith(":generateContent")][0]
    assert "thinkingConfig" not in generated["generationConfig"] and "store" not in generated


def test_worker_not_ready_means_noop(make_engine):
    from siriusx_prism.optimizer import NoSupervisor
    result = send(make_engine(supervisor=NoSupervisor()))
    assert result["strategy"] == "NO_OP" and result["reason"] == "CAPACITY"


def test_accounting_mismatch_pauses_optimization(make_engine, fake):
    engine = make_engine()
    fake.prompt_offset = 3
    result = send(engine)
    assert result["strategy"] == "DEDUPLICATE" and result["warning"] == "ACCOUNTING"
    assert "GEMINI/gemini-3.8-flash" in engine.settings_store.load().optimization_paused_models
    fake.prompt_offset = 0
    assert send(engine)["reason"] == "PAUSED"


def test_inconsistent_usage_on_optimized_request_fails_closed(make_engine, fake):
    engine = make_engine()
    fake.cached = None
    original = fake.__call__

    def broken(request):
        response = original(request)
        if str(request.url).endswith(":generateContent"):
            import json as _json
            import httpx as _httpx
            value = _json.loads(response.content)
            value["usageMetadata"]["totalTokenCount"] += 5
            return _httpx.Response(200, json=value)
        return response
    engine.session._transport = __import__("httpx").MockTransport(broken)
    with pytest.raises(PrismError) as error:
        send(engine)
    assert error.value.code is Code.ACCOUNTING
    row = engine.ledger.history()[0]
    assert row["status"] == "FAILED" and row["charged_usd"] == row["hold_usd"]
    assert "GEMINI/gemini-3.8-flash" in engine.settings_store.load().optimization_paused_models


def test_noop_count_mismatch_is_billed_from_usage_without_warning(make_engine, fake):
    engine = make_engine()
    fake.prompt_offset = 2
    result = engine.send({"provider": "GEMINI", "prompt": "Hello"})
    assert result["warning"] is None and result["strategy"] == "NO_OP"
    assert engine.settings_store.load().optimization_paused_models == []


def test_budget_limits_refuse_before_any_generation(make_engine, fake):
    engine = make_engine()
    engine.settings_store.update({"per_request_usd": "0.0001"})
    with pytest.raises(PrismError) as error:
        send(engine)
    assert error.value.code is Code.BUDGET_REQUEST
    assert not [u for u, _, _ in fake.calls if u.endswith(":generateContent")]


def test_daily_limit_counts_existing_spend(make_engine):
    engine = make_engine()
    engine.settings_store.update({"daily_usd": "0.0062", "per_request_usd": "0.0062"})
    send(engine)
    with pytest.raises(PrismError) as error:
        send(engine)
    assert error.value.code is Code.BUDGET_DAILY


def test_provider_errors_are_not_retried_and_pause_after_three(make_engine, fake):
    engine = make_engine()
    fake.generate_status = 503
    for _ in range(3):
        with pytest.raises(PrismError) as error:
            engine.send({"provider": "GEMINI", "prompt": "Hello"})
        assert error.value.code is Code.PROVIDER_ERROR
    with pytest.raises(PrismError) as error:
        engine.send({"provider": "GEMINI", "prompt": "Hello"})
    assert error.value.code is Code.PROVIDER_PAUSED
    assert len([u for u, _, _ in fake.calls if u.endswith(":generateContent")]) == 3
    failed = engine.ledger.history()
    assert all(r["charged_usd"] == "0" for r in failed)  # HTTP 503 is not billed


def test_bad_key_is_reported(make_engine, fake):
    fake.count_status = 403
    with pytest.raises(PrismError) as error:
        make_engine().send({"provider": "GEMINI", "prompt": "Hello"})
    assert error.value.code is Code.KEY_REJECTED


def test_truncated_answer_is_returned_with_flag(make_engine, fake):
    fake.finish = "MAX_TOKENS"
    result = make_engine().send({"provider": "GEMINI", "prompt": "Hello"})
    assert result["truncated"] is True


def test_blocked_answer(make_engine, fake):
    fake.finish = "SAFETY"
    with pytest.raises(PrismError) as error:
        make_engine().send({"provider": "GEMINI", "prompt": "Hello"})
    assert error.value.code is Code.RESPONSE_BLOCKED


def test_inception_passthrough_and_cost(make_engine, fake):
    result = make_engine().send({"provider": "INCEPTION", "model": "mercury-3", "prompt": "Hi",
                                 "documents": duplicate_documents()})
    assert result["strategy"] == "NO_OP" and result["text"] == "Mercury says hi."
    body = [b for u, b, _ in fake.calls if "inceptionlabs" in u][0]
    assert body["model"] == "mercury-3" and body["stream"] is False
    assert Decimal(result["cost_usd"]) == (Decimal(20) * Decimal("0.20") + Decimal(5) * Decimal("0.70")) / 1_000_000


def test_inception_null_content_fails_closed(make_engine, fake):
    fake.inception_payload = {"model": "mercury-3", "choices": [{"index": 0, "finish_reason": "stop",
        "message": {"role": "assistant", "content": None}}],
        "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}}
    with pytest.raises(PrismError) as error:
        make_engine().send({"provider": "INCEPTION", "prompt": "Hi"})
    assert error.value.code is Code.RESPONSE_INVALID


def test_missing_key(make_engine):
    engine = make_engine()
    engine.keys.delete("GEMINI")
    with pytest.raises(PrismError) as error:
        engine.send({"provider": "GEMINI", "prompt": "Hi"})
    assert error.value.code is Code.KEY_MISSING


def test_keys_go_only_to_their_provider_and_never_to_disk(make_engine, fake, tmp_path):
    engine = make_engine()
    send(engine)
    engine.send({"provider": "INCEPTION", "prompt": "Hi"})
    for url, _, headers in fake.calls:
        if "generativelanguage" in url:
            assert headers.get("x-goog-api-key") == "TEST-GEMINI-KEY-1234" and "authorization" not in headers
        else:
            assert headers.get("authorization") == "Bearer TEST-INCEPTION-KEY-9876"
            assert "x-goog-api-key" not in headers
    for path in tmp_path.rglob("*"):
        if path.is_file():
            data = path.read_bytes()
            assert b"TEST-GEMINI-KEY" not in data and b"TEST-INCEPTION-KEY" not in data


def test_transcripts_only_when_enabled(make_engine, tmp_path):
    engine = make_engine()
    result = engine.send({"provider": "GEMINI", "prompt": "Secret prompt text"})
    assert engine.ledger.transcript(result["id"]) is None
    assert b"Secret prompt text" not in (tmp_path / "prism.sqlite3").read_bytes()
    engine.settings_store.update({"save_transcripts": True})
    result = engine.send({"provider": "GEMINI", "prompt": "Saved prompt"})
    assert engine.ledger.transcript(result["id"])["prompt"] == "Saved prompt"
