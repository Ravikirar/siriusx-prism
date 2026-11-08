"""Explicit in-memory provider metadata, with no network discovery or defaults."""
from dataclasses import dataclass

from .contracts import ProviderCapabilities, ProviderPricing
from .pricing import ExpectedTokenCost, PricingSchedule, TokenUsage, expected_token_cost


@dataclass(frozen=True, slots=True, kw_only=True)
class ProviderRecord:
    pricing: PricingSchedule
    capabilities: ProviderCapabilities


class ProviderRegistry:
    def __init__(self) -> None:
        self._records: dict[tuple[str, str], ProviderRecord] = {}

    def register(self, pricing: PricingSchedule | ProviderPricing, capabilities: ProviderCapabilities,
                 *, replace: bool = False) -> None:
        if isinstance(pricing, ProviderPricing):
            pricing = PricingSchedule.from_contract(pricing)
        if not isinstance(pricing, PricingSchedule) or not isinstance(capabilities, ProviderCapabilities):
            raise TypeError("Pricing and capabilities contracts required")
        if (pricing.provider, pricing.model) != (capabilities.provider, capabilities.model):
            raise ValueError("Pricing and capability identities must match")
        key = (pricing.provider, pricing.model)
        if key in self._records and not replace:
            raise ValueError("Provider/model already registered; replace explicitly")
        self._records[key] = ProviderRecord(pricing=pricing, capabilities=capabilities)

    def get(self, provider: str, model: str) -> ProviderRecord:
        return self._records[(provider, model)]

    def keys(self) -> tuple[tuple[str, str], ...]:
        return tuple(sorted(self._records))

    def quote(self, provider: str, model: str, usage: TokenUsage) -> ExpectedTokenCost:
        record = self.get(provider, model)
        caps = record.capabilities
        if usage.input_tokens + usage.output_tokens > caps.context_window:
            raise ValueError("Estimated input plus output exceeds provider context window")
        effective = usage
        if not caps.supports_prompt_cache or usage.cacheable_input_tokens < caps.cache_minimum_tokens:
            effective = TokenUsage(input_tokens=usage.input_tokens, output_tokens=usage.output_tokens)
        return expected_token_cost(record.pricing, effective)
