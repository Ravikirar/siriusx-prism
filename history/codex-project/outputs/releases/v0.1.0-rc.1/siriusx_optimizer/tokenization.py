"""Stateless text counting; plugins must obey the same no-retention contract."""
from __future__ import annotations

from typing import cast

from dataclasses import dataclass
import math
from typing import Callable, Protocol
from .plugins.execution import invoke_callback
from .plugins.registration import CallbackKind
from .numeric import MAX_TOKENS, sane_number


@dataclass(frozen=True, slots=True, kw_only=True)
class TokenCount:
    estimated_token_count: int
    tokenizer_confidence: float
    exact: bool

    def __post_init__(self) -> None:
        if type(self.estimated_token_count) is not int or self.estimated_token_count < 0:
            raise ValueError("Token count must be a nonnegative integer")
        sane_number(self.estimated_token_count, minimum=0, maximum=MAX_TOKENS)
        if type(self.tokenizer_confidence) not in (int, float) or not math.isfinite(self.tokenizer_confidence) or not 0 <= self.tokenizer_confidence <= 1:
            raise ValueError("Tokenizer confidence must be in [0, 1]")
        if type(self.exact) is not bool or self.exact != (self.tokenizer_confidence == 1):
            raise ValueError("Only exact counts can claim confidence 1")


class TokenCounter(Protocol):
    def count(self, text: str) -> TokenCount:
        """Inspect text only for this call. Never retain, log, or transmit it."""
        ...


class HeuristicTokenCounter:
    """UTF-8 byte/4 heuristic, not a model tokenizer or a guaranteed bound.

    Confidence is a conservative indicator, not a calibrated probability.
    Unicode and code may differ substantially from any provider's tokenizer.
    """
    __slots__ = ()

    def count(self, text: str) -> TokenCount:
        if type(text) is not str:
            del text
            raise TypeError("Text required")
        failed = False
        size = 0
        try:
            size = len(text.encode("utf-8"))
        except UnicodeError:
            failed = True
        if failed:
            del text
            raise ValueError("Text is not valid UTF-8")
        return TokenCount(estimated_token_count=(size + 3) // 4,
            tokenizer_confidence=0.35 if text.isascii() else 0.2, exact=False)


class FunctionTokenCounter:
    """Adapt a trusted local tokenizer's count function without retaining inputs.

    The callable is stored; input text and token results are not. A caller-supplied
    callable must itself be stateless with respect to input content. This adapter
    cannot sandbox arbitrary Python code or certify a tokenizer's claimed accuracy.
    """
    __slots__ = ("_count_function", "_exact", "_confidence")

    def __init__(self, count_function: Callable[[str], int], *, exact: bool,
                 tokenizer_confidence: float | None = None) -> None:
        if not callable(count_function):
            raise TypeError("Count function required")
        confidence = (1.0 if exact else 0.5) if tokenizer_confidence is None else tokenizer_confidence
        TokenCount(estimated_token_count=0, tokenizer_confidence=confidence, exact=exact)
        self._count_function = count_function
        self._exact = exact
        self._confidence = confidence

    def count(self, text: str) -> TokenCount:
        if type(text) is not str:
            del text
            raise TypeError("Text required")
        failed = False
        result = None
        try:
            result = TokenCount(estimated_token_count=invoke_callback(self._count_function, text, kind=CallbackKind.TEXT_COUNTER),
                tokenizer_confidence=self._confidence, exact=self._exact)
        except Exception:
            failed = True
        if failed:
            del text
            raise ValueError("Token counter failed")
        return cast(TokenCount, result)


from .plugins.execution import _register_internal_type
_register_internal_type(HeuristicTokenCounter)
_register_internal_type(FunctionTokenCounter)
