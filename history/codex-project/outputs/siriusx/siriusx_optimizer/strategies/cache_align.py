"""Only adapter-authorized top-level object ordering; never reorder chat turns."""
from typing import Protocol
from ..plugins.execution import invoke_method
from ..plugins.registration import CallbackKind
from ..enums import ReasonCode, Strategy
from .base import BaseStrategy


class CacheAlignmentAdapter(Protocol):
    def supports(self, capabilities) -> bool: ...
    def field_order(self, request: dict) -> tuple[str, ...]: ...


class CacheAlignStrategy(BaseStrategy):
    strategy = Strategy.CACHE_ALIGN

    def __init__(self, adapter: CacheAlignmentAdapter | None = None):
        self._adapter = adapter

    def _strategy_preconditions(self, request, context):
        if not context.capabilities.supports_prompt_cache or not context.features.cache_eligible:
            return ReasonCode.CAPABILITY_UNAVAILABLE
        if not context.features.stable_prefix_reusable and self._adapter is not None and invoke_method(self._adapter, "supports", context.capabilities, kind=CallbackKind.CAPABILITY) is not True:
            return ReasonCode.CAPABILITY_UNAVAILABLE

    def _transform(self, request, context):
        if context.features.stable_prefix_reusable or self._adapter is None:
            return request
        order = invoke_method(self._adapter, "field_order", request, kind=CallbackKind.CACHE_ORDER)
        if type(order) is not tuple or any(type(key) is not str for key in order) or len(order) != len(request) or set(order) != set(request):
            raise ValueError("Complete field permutation required")
        return {key: request[key] for key in order}


from ..plugins.execution import _register_internal_type
_register_internal_type(CacheAlignStrategy)
