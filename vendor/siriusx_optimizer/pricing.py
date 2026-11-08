"""Configurable token prices and expected cache billing. No built-in prices."""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation, localcontext
import re
from typing import cast

from .contracts import ProviderPricing
from .numeric import MAX_MONEY, MAX_TOKENS, NumericBoundsError, sane_number

MILLION = Decimal(1_000_000)
ZERO = Decimal(0)
type DecimalInput = Decimal | str | int | float


def decimal_value(value: DecimalInput, name: str, *, maximum: Decimal | None = None) -> Decimal:
    """Convert via decimal text, avoiding float arithmetic and binary expansions."""
    if type(value) not in (Decimal, str, int, float):
        raise TypeError(f"{name}: decimal number required")
    try:
        result = Decimal(str(value))
    except InvalidOperation as exc:
        raise ValueError(f"{name}: invalid decimal number") from exc
    ceiling = Decimal(MAX_MONEY) if maximum is None else maximum
    if not result.is_finite() or result < ZERO or result > ceiling:
        raise NumericBoundsError(f"{name}: out of range")
    sane_number(result, minimum=0, maximum=ceiling)
    return result


def token_count(value: int, name: str) -> None:
    if type(value) is not int or value < 0 or value > MAX_TOKENS:
        raise NumericBoundsError(f"{name}: nonnegative integer required")


def identifier(value: str, name: str) -> None:
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_.:/-]{1,128}", value):
        raise ValueError(f"{name}: metadata identifier required")


@dataclass(frozen=True, slots=True, kw_only=True)
class PricingSchedule:
    """Decimal companion to the frozen ProviderPricing contract.

    Use decimal strings or Decimal for exact configuration. Long-context prices
    apply to the whole request when input tokens strictly exceed the threshold.
    A missing long-context output rate inherits the ordinary output rate.
    """

    provider: str
    model: str
    input_cost_per_million: Decimal
    cached_input_cost_per_million: Decimal | None
    output_cost_per_million: Decimal
    currency: str = "USD"
    long_context_threshold_tokens: int | None = None
    long_context_input_cost_per_million: Decimal | None = None
    long_context_cached_input_cost_per_million: Decimal | None = None
    long_context_output_cost_per_million: Decimal | None = None

    def __post_init__(self) -> None:
        identifier(self.provider, "provider")
        identifier(self.model, "model")
        if not isinstance(self.currency, str) or not re.fullmatch(r"[A-Z]{3}", self.currency):
            raise ValueError("currency: uppercase three-letter code required")
        for name in ("input_cost_per_million", "cached_input_cost_per_million", "output_cost_per_million",
            "long_context_input_cost_per_million", "long_context_cached_input_cost_per_million", "long_context_output_cost_per_million"):
            value = getattr(self, name)
            if value is not None:
                object.__setattr__(self, name, decimal_value(value, name))
            elif name in ("input_cost_per_million", "output_cost_per_million"):
                raise ValueError(f"{name}: required")
        threshold = self.long_context_threshold_tokens
        if threshold is not None:
            token_count(threshold, "long_context_threshold_tokens")
            if threshold == 0 or self.long_context_input_cost_per_million is None:
                raise ValueError("Long-context pricing requires positive threshold and input rate")
        elif any(getattr(self, name) is not None for name in ("long_context_input_cost_per_million",
            "long_context_cached_input_cost_per_million", "long_context_output_cost_per_million")):
            raise ValueError("Long-context rates require a threshold")

    @classmethod
    def from_contract(cls, pricing: ProviderPricing) -> PricingSchedule:
        return cls(**pricing.to_dict())


@dataclass(frozen=True, slots=True, kw_only=True)
class TokenUsage:
    input_tokens: int
    output_tokens: int
    cacheable_input_tokens: int = 0
    cache_hit_probability: DecimalInput = ZERO

    def __post_init__(self) -> None:
        for name in ("input_tokens", "output_tokens", "cacheable_input_tokens"):
            token_count(getattr(self, name), name)
        if self.cacheable_input_tokens > self.input_tokens:
            raise ValueError("Cacheable input exceeds total input")
        object.__setattr__(self, "cache_hit_probability", decimal_value(
            self.cache_hit_probability, "cache_hit_probability", maximum=Decimal(1)))


@dataclass(frozen=True, slots=True, kw_only=True)
class ExpectedTokenCost:
    expected_cached_tokens: Decimal
    expected_uncached_tokens: Decimal
    cached_input_cost: Decimal
    uncached_input_cost: Decimal
    output_cost: Decimal
    total_cost: Decimal
    cache_discount_usd: Decimal
    long_context_applied: bool


def expected_token_cost(pricing: PricingSchedule | ProviderPricing, usage: TokenUsage) -> ExpectedTokenCost:
    """Expected bill = full uncached bill minus the probability-weighted discount.

    Cached tokens are a potential cacheable pool, not an observed hit count.
    A positive expected hit with unknown cached prices cannot be priced safely.
    Currency conversion is intentionally outside this module.
    """
    if isinstance(pricing, ProviderPricing):
        pricing = PricingSchedule.from_contract(pricing)
    if not isinstance(pricing, PricingSchedule) or not isinstance(usage, TokenUsage):
        raise TypeError("PricingSchedule and TokenUsage required")
    pricing.__post_init__()
    usage.__post_init__()
    if pricing.currency != "USD":
        raise ValueError("Convert pricing to USD before economic comparison")
    long_context = pricing.long_context_threshold_tokens is not None and usage.input_tokens > pricing.long_context_threshold_tokens
    input_rate = pricing.long_context_input_cost_per_million if long_context else pricing.input_cost_per_million
    cached_rate = pricing.long_context_cached_input_cost_per_million if long_context else pricing.cached_input_cost_per_million
    output_rate = (pricing.long_context_output_cost_per_million if long_context and pricing.long_context_output_cost_per_million is not None else pricing.output_cost_per_million)
    with localcontext() as ctx:
        ctx.prec = 50
        cached_tokens = Decimal(usage.cacheable_input_tokens) * cast(Decimal, usage.cache_hit_probability)
        if cached_tokens and cached_rate is None:
            raise ValueError("Expected cache hits require a configured cached-input rate")
        uncached_tokens = Decimal(usage.input_tokens) - cached_tokens
        cached_cost = cached_tokens * (cached_rate if cached_rate is not None else ZERO) / MILLION
        uncached_cost = uncached_tokens * cast(Decimal, input_rate) / MILLION
        output_cost = Decimal(usage.output_tokens) * output_rate / MILLION
        discount = cached_tokens * (cast(Decimal, input_rate) - cast(Decimal, cached_rate if cached_rate is not None else input_rate)) / MILLION
        return ExpectedTokenCost(expected_cached_tokens=cached_tokens, expected_uncached_tokens=uncached_tokens,
            cached_input_cost=cached_cost, uncached_input_cost=uncached_cost, output_cost=output_cost,
            total_cost=cached_cost + uncached_cost + output_cost, cache_discount_usd=discount,
            long_context_applied=long_context)
