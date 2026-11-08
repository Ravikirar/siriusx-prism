"""Supported models and configured price snapshots.

Prices are configured estimates used for spending limits and savings
estimates. They are not invoices. Users can override any price in Settings.
Where a provider announced a future price change, the schedule switches on
that date so budget holds stay conservative.
"""
from dataclasses import dataclass, replace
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
    reasoning_effort: str | None = None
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


GOOGLE_PRICING = "Google Gemini API pricing (aistudio.google.com/docs/pricing)"
INCEPTION_LIST = "Inception list price (docs.inceptionlabs.ai/get-started/models)"


def _gemini_flash_schedule():
    return (Price(date(2026, 1, 1), Decimal("0.75"), Decimal("0.075"), Decimal("3.75"), GOOGLE_PRICING),
            Price(date(2027, 1, 1), Decimal("1.50"), Decimal("0.15"), Decimal("7.50"), GOOGLE_PRICING))


CATALOG: tuple[ModelProfile, ...] = (
    ModelProfile(
        provider="GEMINI", model_id="gemini-3.8-flash", label="Gemini 3.8 Flash",
        prices=_gemini_flash_schedule(),
        context_window=1_048_576, max_output_tokens=65_536,
        optimization_qualified=True, cache_minimum_tokens=4096, thinking_level="low",
        note="Duplicate removal qualified on live matched pairs."),
    ModelProfile(
        provider="GEMINI", model_id="gemini-4-argon", label="Gemini 4 Argon",
        prices=(Price(date(2026, 9, 30), Decimal("2.00"), Decimal("0.10"), Decimal("10.00"), GOOGLE_PRICING),
                Price(date(2026, 12, 1), Decimal("4.00"), Decimal("0.20"), Decimal("20.00"), GOOGLE_PRICING)),
        context_window=1_048_576, max_output_tokens=65_536,
        note="Google's flagship reasoning model. Sent as-is. Paid tier only.", experimental=True),
    ModelProfile(
        provider="GEMINI", model_id="gemini-3.6-flash", label="Gemini 3.6 Flash",
        prices=_gemini_flash_schedule(),
        context_window=1_048_576, max_output_tokens=65_536,
        note="Previous-generation Flash. Sent as-is."),
    ModelProfile(
        provider="GEMINI", model_id="gemini-3.5-flash-lite", label="Gemini 3.5 Flash-Lite",
        prices=(Price(date(2026, 1, 1), Decimal("0.30"), Decimal("0.03"), Decimal("2.50"), GOOGLE_PRICING),),
        context_window=1_048_576, max_output_tokens=65_536,
        note="Low-cost model. Sent as-is."),
    ModelProfile(
        provider="INCEPTION", model_id="mercury-3", label="Mercury 3",
        prices=(Price(date(2026, 10, 16), Decimal("0.20"), Decimal("0.02"), Decimal("0.70"), INCEPTION_LIST),),
        context_window=1_000_000, max_output_tokens=131_072, reasoning_effort="low",
        note="Inception's newest diffusion model. Sent as-is. Prices shown are list prices; "
             "Inception's launch discount may make your bill lower."),
    ModelProfile(
        provider="INCEPTION", model_id="mercury-2.5", label="Mercury 2.5",
        prices=(Price(date(2026, 1, 1), Decimal("0.20"), Decimal("0.02"), Decimal("0.75"), INCEPTION_LIST),),
        context_window=260_000, max_output_tokens=65_536,
        note="Sent as-is. Inception may retire this model; Mercury 3 replaces it."),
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
