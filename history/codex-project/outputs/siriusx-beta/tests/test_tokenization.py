"""Test local counters without installing tokenizers or using a network."""
from dataclasses import FrozenInstanceError

import pytest

from siriusx_optimizer.tokenization import FunctionTokenCounter, HeuristicTokenCounter, TokenCount


@pytest.mark.parametrize("text", ["Hello world", "नमस्ते दुनिया", "😀👨‍👩‍👧‍👦🚀", "```python\nprint('hello')\n```", "", "   "])
def test_heuristic_reports_uncertainty_for_all_scripts(text):
    result = HeuristicTokenCounter().count(text)
    assert result.estimated_token_count == (len(text.encode("utf-8")) + 3) // 4
    assert not result.exact and 0 < result.tokenizer_confidence < 1
    assert result.estimated_token_count > 0 if text else result.estimated_token_count == 0


def test_non_ascii_has_lower_heuristic_confidence():
    counter = HeuristicTokenCounter()
    assert counter.count("नमस्ते").tokenizer_confidence < counter.count("hello").tokenizer_confidence


def test_trusted_exact_plugin_and_estimated_plugin_are_distinct():
    # A character tokenizer is exact only for its own synthetic TEST tokenizer.
    exact = FunctionTokenCounter(len, exact=True)
    estimated = FunctionTokenCounter(len, exact=False, tokenizer_confidence=0.75)
    assert exact.count("emoji😀").estimated_token_count == 6
    assert exact.count("emoji😀").exact
    assert exact.count("emoji😀").tokenizer_confidence == 1
    assert not estimated.count("emoji😀").exact
    assert estimated.count("emoji😀").tokenizer_confidence == 0.75


@pytest.mark.parametrize("count,confidence,exact", [(-1, 0.5, False), (1.5, 0.5, False),
    (True, 0.5, False), (1, float("nan"), False), (1, float("inf"), False),
    (1, 1.1, False), (1, -0.1, False), (1, True, True), (1, 1, False),
    (1, 0.9, True), (1, 0.5, "yes")])
def test_invalid_token_results_rejected(count, confidence, exact):
    with pytest.raises((TypeError, ValueError)):
        TokenCount(estimated_token_count=count, tokenizer_confidence=confidence, exact=exact)


@pytest.mark.parametrize("text", [None, b"bytes", {}, [], 12])
def test_counters_reject_non_text(text):
    for counter in (HeuristicTokenCounter(), FunctionTokenCounter(len, exact=True)):
        with pytest.raises(TypeError):
            counter.count(text)


@pytest.mark.parametrize("value", [None, True, -1, [], "123", float("nan")])
def test_plugin_invalid_return_is_sanitized(value):
    counter = FunctionTokenCounter(lambda _: value, exact=True)
    with pytest.raises(ValueError, match="Token counter failed") as caught:
        counter.count("SECRET_NEVER_PERSIST_4827")
    assert caught.value.__context__ is None and caught.value.__cause__ is None
    assert "SECRET" not in str(caught.value)


def test_plugin_exception_cannot_leak_content():
    def exploding(text):
        raise RuntimeError(text)
    counter = FunctionTokenCounter(exploding, exact=True)
    with pytest.raises(ValueError) as caught:
        counter.count("PRIVATE_TOKENIZER_EXCEPTION_7362")
    assert "PRIVATE" not in str(caught.value)
    assert caught.value.__context__ is None
    tb = caught.value.__traceback__
    while tb:
        if tb.tb_frame.f_code.co_name == "count":
            assert "text" not in tb.tb_frame.f_locals
        tb = tb.tb_next


def test_counter_keeps_no_content_results_or_cache():
    counter = FunctionTokenCounter(len, exact=True)
    result = counter.count("SECRET_NO_CACHE_6391")
    assert counter._count_function is len
    assert set(FunctionTokenCounter.__slots__) == {"_count_function", "_exact", "_confidence"}
    assert HeuristicTokenCounter.__slots__ == ()
    assert "SECRET" not in repr(result)
    with pytest.raises(FrozenInstanceError):
        result.exact = False


def test_counter_constructor_rejects_non_callable():
    with pytest.raises(TypeError):
        FunctionTokenCounter(None, exact=True)


def test_invalid_unicode_error_does_not_retain_original_text():
    with pytest.raises(ValueError) as caught:
        HeuristicTokenCounter().count("SECRET_SURROGATE_63278\ud800")
    assert "SECRET" not in str(caught.value)
    assert caught.value.__context__ is None
    tb = caught.value.__traceback__
    while tb:
        if tb.tb_frame.f_code.co_name == "count":
            assert "text" not in tb.tb_frame.f_locals
        tb = tb.tb_next
