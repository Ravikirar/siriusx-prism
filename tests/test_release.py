"""Release-1.0 behaviour: total limit, beta spending import, Inception request
shape and cached-token cost, update manifest, catalog sanity."""
import sqlite3
from datetime import date
from decimal import Decimal

import httpx
import pytest

from siriusx_prism import legacy, models, updates
from siriusx_prism.errors import Code, PrismError
from siriusx_prism.ledger import Ledger


def make_beta_ledger(path, baseline, rows):
    db = sqlite3.connect(path)
    db.executescript("CREATE TABLE dispatch (request TEXT, amount TEXT, hour INTEGER, day INTEGER);"
                     "CREATE TABLE admission (request TEXT PRIMARY KEY, day INTEGER);"
                     "CREATE TABLE baseline (amount TEXT);")
    db.execute("INSERT INTO baseline VALUES (?)", (baseline,))
    db.executemany("INSERT INTO dispatch VALUES (?,?,?,?)", rows)
    db.commit()
    db.close()
    return path


OWNER_ROWS = [("a", "0", 10, 1), ("a", "0.00192975", 10, 1), ("b", "0.02", 11, 1), ("c", "0.02", 12, 1)]
CAMPAIGN_ROWS = [("x", "0", 5, 1), ("x", "0", 5, 1), ("x", "0.004395", 5, 1)]


def test_beta_import_is_read_only_and_union_safe(tmp_path):
    seed = make_beta_ledger(tmp_path / "seed.sqlite3", "0.20914973", OWNER_ROWS[:2])
    owner = make_beta_ledger(tmp_path / "owner.sqlite3", "0.20914973", OWNER_ROWS)
    campaign = make_beta_ledger(tmp_path / "campaign.sqlite3", "0.20914973", CAMPAIGN_ROWS)
    before = {p: p.read_bytes() for p in (seed, owner, campaign)}
    (tmp_path / "app").mkdir()
    ledger = Ledger(tmp_path / "app")
    for path in (seed, owner, owner, campaign):  # snapshot, its successor, a repeat, a second ledger
        info = legacy.read(path)
        ledger.import_legacy(info["rows"], baseline=info["baseline"], sha256=info["sha256"])
    expected = Decimal("0.20914973") + Decimal("0.00192975") + Decimal("0.04") + Decimal("0.004395")
    assert ledger.committed()["carried_usd"] == expected
    assert all(p.read_bytes() == before[p] for p in before)
    assert ledger.legacy_imported(legacy.read(owner)["sha256"])


def test_import_rejects_other_files(tmp_path):
    other = tmp_path / "x.sqlite3"
    db = sqlite3.connect(other)
    db.execute("CREATE TABLE t (a)")
    db.commit()
    db.close()
    for path in (other, tmp_path / "missing.sqlite3"):
        with pytest.raises(PrismError) as error:
            legacy.read(path)
        assert error.value.code is Code.IMPORT_INVALID
    (tmp_path / "text.sqlite3").write_text("not a database")
    with pytest.raises(PrismError):
        legacy.read(tmp_path / "text.sqlite3")


def test_total_limit_includes_carried_spending(make_engine, fake, tmp_path):
    engine = make_engine()
    beta = make_beta_ledger(tmp_path / "beta.sqlite3", "0.20914973", OWNER_ROWS)
    info = legacy.read(beta)
    engine.ledger.import_legacy(info["rows"], baseline=info["baseline"], sha256=info["sha256"])
    carried = engine.ledger.committed()["carried_usd"]
    engine.settings_store.update({"lifetime_usd": str(carried + Decimal("0.0001"))})
    with pytest.raises(PrismError) as error:
        engine.send({"provider": "GEMINI", "prompt": "Hello"})
    assert error.value.code is Code.BUDGET_TOTAL
    assert not [u for u, _, _ in fake.calls if u.endswith(":generateContent")]
    engine.settings_store.update({"lifetime_usd": "1.00"})
    engine.send({"provider": "GEMINI", "prompt": "Hello"})
    spend = engine.ledger.committed()
    assert spend["total_usd"] > carried and spend["total_usd"] <= Decimal("1.00")
    engine.ledger.delete_everything()
    assert engine.ledger.committed()["total_usd"] == carried  # imported history survives a history wipe


def test_lifetime_setting_validation(make_engine):
    store = make_engine().settings_store
    assert store.update({"lifetime_usd": "abc"}).lifetime_usd == ""
    assert store.update({"lifetime_usd": "1"}).lifetime_usd == "1.00"
    assert store.update({"lifetime_usd": ""}).lifetime() is None


def test_inception_request_shape_and_cached_cost(make_engine, fake):
    engine = make_engine()
    engine.settings_store.update({"temperature": 0.1})
    fake.inception_payload = {"model": "mercury-3", "choices": [{"index": 0, "finish_reason": "stop",
        "message": {"role": "assistant", "content": "Cached hello."}}],
        "usage": {"prompt_tokens": 1000, "completion_tokens": 50, "total_tokens": 1050,
                  "prompt_tokens_details": {"cached_tokens": 600},
                  "completion_tokens_details": {"reasoning_tokens": 20}}}
    result = engine.send({"provider": "INCEPTION", "model": "mercury-3", "prompt": "Hi"})
    body = [b for u, b, _ in fake.calls if "inceptionlabs" in u][-1]
    assert body["temperature"] == 0.5 and body["reasoning_effort"] == "low"
    assert body["max_completion_tokens"] == 1024
    expected = (Decimal(400) * Decimal("0.20") + Decimal(600) * Decimal("0.02") + Decimal(50) * Decimal("0.70")) / 1_000_000
    assert Decimal(result["cost_usd"]) == expected


def test_mercury_25_has_no_reasoning_field(make_engine, fake):
    fake.inception_payload = {"model": "mercury-2.5", "choices": [{"index": 0, "finish_reason": "stop",
        "message": {"role": "assistant", "content": "ok"}}],
        "usage": {"prompt_tokens": 3, "completion_tokens": 1, "total_tokens": 4}}
    make_engine().send({"provider": "INCEPTION", "model": "mercury-2.5", "prompt": "Hi"})
    body = [b for u, b, _ in fake.calls if "inceptionlabs" in u][-1]
    assert "reasoning_effort" not in body


def test_bad_cached_tokens_fail_closed(make_engine, fake):
    fake.inception_payload = {"model": "mercury-3", "choices": [{"index": 0, "finish_reason": "stop",
        "message": {"role": "assistant", "content": "x"}}],
        "usage": {"prompt_tokens": 3, "completion_tokens": 1, "total_tokens": 4,
                  "prompt_tokens_details": {"cached_tokens": 9}}}
    with pytest.raises(PrismError) as error:
        make_engine().send({"provider": "INCEPTION", "prompt": "Hi"})
    assert error.value.code is Code.RESPONSE_INVALID


def test_second_request_while_busy_is_refused(make_engine):
    engine = make_engine()
    engine._busy.acquire()
    try:
        with pytest.raises(PrismError) as error:
            engine.send({"provider": "GEMINI", "prompt": "Hello"})
        assert error.value.code is Code.BUSY
    finally:
        engine._busy.release()


def test_catalog_prices_and_schedule():
    flash = models.find("GEMINI", "gemini-3.8-flash")
    assert flash.price_on(date(2026, 12, 31)).input_per_million == Decimal("0.75")
    assert flash.price_on(date(2027, 1, 1)).output_per_million == Decimal("7.50")
    argon = models.find("GEMINI", "gemini-4-argon")
    assert argon.price_on(date(2026, 12, 1)).input_per_million == Decimal("4.00")
    assert [p.model_id for p in models.CATALOG if p.optimization_qualified] == ["gemini-3.8-flash"]
    for profile in models.CATALOG:
        for price in profile.prices:
            assert price.cached_input_per_million <= price.input_per_million
    assert models.find("GEMINI", "gemini-3.1-flash-lite") is None


def manifest_session(payload, status=200):
    def handler(request):
        assert request.url.host == "siriusxai.com"
        assert not request.content and "authorization" not in request.headers
        return httpx.Response(status, json=payload)
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_update_manifest(monkeypatch):
    config = {"update_manifest": "https://siriusxai.com/downloads/siriusx-prism/latest.json",
              "homepage": "https://siriusxai.com/prism"}
    monkeypatch.setattr(updates, "release_config", lambda: config)
    found = updates.check(manifest_session({"version": "1.0.1",
        "download": "https://siriusxai.com/downloads/siriusx-prism/windows"}))
    assert found["update"] is True and found["url"].startswith("https://siriusxai.com/")
    same = updates.check(manifest_session({"version": "1.0.0", "download": "https://evil.example/x"}))
    assert same["update"] is False and same["url"] == "https://siriusxai.com/prism"
    assert updates.check(manifest_session({}, status=500))["error"]
    assert not updates.is_download_link("https://siriusxai.com.evil.example/x")


def test_key_checks_never_cost_money(make_engine, fake):
    engine = make_engine()
    assert engine.test_key("INCEPTION", "NEW-INCEPTION-KEY-0000")["checked"] is False
    assert engine.test_key("GEMINI", "NEW-GEMINI-KEY-0000")["checked"] is True
    assert [u.rsplit(":", 1)[-1] for u, _, _ in fake.calls] == ["countTokens"]
    assert engine.ledger.history() == []


def test_frozen_layout_resources_exist():
    from pathlib import Path
    ui = Path(__file__).resolve().parents[1] / "src" / "siriusx_prism" / "ui"
    html = (ui / "index.html").read_text(encoding="utf-8")
    for name in ("app.css", "app.js", "markdown.js", "mock.js"):
        assert (ui / name).is_file() and name in html
    assert "style=" not in (ui / "app.js").read_text(encoding="utf-8").replace("n.style.width", "")


def test_preview_is_free_and_matches_send(make_engine, fake):
    from conftest import duplicate_documents
    engine = make_engine()
    payload = {"provider": "GEMINI", "model": "gemini-3.8-flash", "prompt": "Summarize the evidence.",
               "documents": duplicate_documents()}
    preview = engine.preview(payload)
    assert preview["would_optimize"] is True and preview["removed_documents"] == 4
    assert all(u.endswith(":countTokens") for u, _, _ in fake.calls)
    assert engine.ledger.history() == []
    result = engine.send(payload)
    assert result["strategy"] == "DEDUPLICATE"
    assert result["forwarded_tokens"] == preview["forwarded_tokens"]
    big = engine.preview({**payload, "documents": duplicate_documents(copies=12)})
    assert big["would_optimize"] is False and big["reason"] == "CACHE_UNKNOWN"
    with pytest.raises(PrismError) as error:
        engine.preview({"provider": "INCEPTION", "prompt": "Hi"})
    assert error.value.code is Code.MODEL_UNSUPPORTED
