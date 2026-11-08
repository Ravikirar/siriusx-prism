"""Supported models and configured price snapshots.

Prices are configured estimates used for spending limits and savings
estimates. They are not invoices. Users can override any price in Settings.
Where a provider announced a future price change, the schedule switches on
that date so budget holds stay conservative.
"""
from dataclasses import dataclass, field, replace
from datetime import date
from decimal import Decimal

PRICES_CHECKED = "2026-11-08"


@dataclass(frozen=True)
class Price:
    effective_from: date
    input_per_million: Decimal
    cached_input_per_million: Decimal
    output_per_million: Decimal
    source: str


@dataclass(frozen=True)
class ModelProfile:
    provider: str            # "GEMINI" or "INCEPTION"
    model_id: str
    label: str
    prices: tuple[Price, ...]
    context_window: int
    max_output_tokens: int
    # Exact-duplicate optimization is enabled only for a model whose implicit
    # cache threshold and accounting were qualified against live receipts.
    optimization_qualified: bool = False
    cache_minimum_tokens: int | None = None
    thinking_level: str | None = None
    note: str = ""
    experimental: bool = False

    def price_on(self, day: date) -> Price:
        current = None
        for price in sorted(self.prices, key=lambda p: p.effective_from):
            if price.effective_from <= day:
                current = price
        if current is None:
            current = min(self.prices, key=lambda p: p.effective_from)
        return current


GOOGLE_PRICING = "Google Gemini API pricing page"
THIRD_PARTY = "Announced change reported by third-party price trackers (verify)"
INCEPTION_EST = "Third-party price trackers; check your Inception dashboard"

CATALOG: tuple[ModelProfile, ...] = (
    ModelProfile(
        provider="GEMINI", model_id="gemini-3.8-flash", label="Gemini 3.8 Flash",
        prices=(
            Price(date(2026, 1, 1), Decimal("0.75"), Decimal("0.075"), Decimal("3.75"), GOOGLE_PRICING),
            Price(date(2027, 1, 1), Decimal("1.50"), Decimal("0.15"), Decimal("7.50"), THIRD_PARTY),
        ),
        context_window=1_048_576, max_output_tokens=65_536,
        optimization_qualified=True, cache_minimum_tokens=4096, thinking_level="low",
        note="Optimization qualified on live matched pairs (exact duplicate removal)."),
    ModelProfile(
        provider="GEMINI", model_id="gemini-3.1-flash-lite", label="Gemini 3.1 Flash-Lite",
        prices=(Price(date(2026, 1, 1), Decimal("0.25"), Decimal("0.025"), Decimal("1.50"), GOOGLE_PRICING),),
        context_window=1_048_576, max_output_tokens=65_536,
        note="Pass-through only. Not yet live-tested with Prism.", experimental=True),
    ModelProfile(
        provider="INCEPTION", model_id="mercury-2.5", label="Mercury 2.5",
        prices=(Price(date(2026, 1, 1), Decimal("0.25"), Decimal("0.25"), Decimal("0.75"), INCEPTION_EST),),
        context_window=128_000, max_output_tokens=16_384,
        note="Pass-through only. Inception cache accounting isn't verified, so Prism never optimizes it."),
    ModelProfile(
        provider="INCEPTION", model_id="mercury-3", label="Mercury 3",
        prices=(Price(date(2026, 10, 19), Decimal("0.20"), Decimal("0.20"), Decimal("0.70"), INCEPTION_EST),),
        context_window=1_000_000, max_output_tokens=131_072,
        note="Pass-through only. Released Oct 2026; not yet live-tested with Prism.", experimental=True),
)

PROVIDERS = {"GEMINI": "Google Gemini", "INCEPTION": "Inception"}


def find(provider: str, model_id: str) -> ModelProfile | None:
    for item in CATALOG:
        if item.provider == provider and item.model_id == model_id:
            return item
    return None


def with_override(profile: ModelProfile, override: dict | None) -> ModelProfile:
    """Apply a user-entered price that replaces the whole schedule."""
    if not override:
        return profile
    try:
        values = [Decimal(str(override[k])) for k in ("input", "cached_input", "output")]
    except (KeyError, ArithmeticError, ValueError, TypeError):
        return profile
    if any(not v.is_finite() or v < 0 or v > 1000 for v in values) or values[1] > values[0]:
        return profile
    return replace(profile, prices=(Price(date(2000, 1, 1), values[0], values[1], values[2],
                                          "Your custom price"),))


def describe(profile: ModelProfile, today: date) -> dict:
    price = profile.price_on(today)
    upcoming = [p for p in profile.prices if p.effective_from > today]
    return {
        "provider": profile.provider, "model": profile.model_id, "label": profile.label,
        "optimization": profile.optimization_qualified, "experimental": profile.experimental,
        "note": profile.note, "max_output_tokens": profile.max_output_tokens,
        "price": {"input": str(price.input_per_million), "cached_input": str(price.cached_input_per_million),
                  "output": str(price.output_per_million), "source": price.source},
        "upcoming": [{"from": p.effective_from.isoformat(), "input": str(p.input_per_million),
                      "output": str(p.output_per_million), "source": p.source} for p in upcoming],
    }
