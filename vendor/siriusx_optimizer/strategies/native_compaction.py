"""Real capability-gated adapter hook; no simulated provider compaction."""
from typing import Protocol
from ..plugins.execution import invoke_method
from ..plugins.registration import CallbackKind
from ..enums import ReasonCode, Strategy
from .base import BaseStrategy, TransformationResult


class NativeCompactionAdapter(Protocol):
    """Return a normalized request; preserve static content and current user turn.

    Production adapters must separately authorize provider execution. Tests use
    local hooks. This protocol is not a claim of support for every wire format.
    """
    def supports(self, capabilities) -> bool: ...
    def compact(self, request: dict, capabilities) -> dict | TransformationResult: ...


class NativeCompactionStrategy(BaseStrategy):
    strategy = Strategy.NATIVE_COMPACTION

    def __init__(self, adapter: NativeCompactionAdapter | None = None):
        self._adapter = adapter

    def _strategy_preconditions(self, request, context):
        if not context.policy.allow_native_compaction:
            return ReasonCode.POLICY_RESTRICTED
        if not context.features.native_compaction_available or not context.capabilities.supports_native_compaction or self._adapter is None:
            return ReasonCode.CAPABILITY_UNAVAILABLE
        if invoke_method(self._adapter, "supports", context.capabilities, kind=CallbackKind.CAPABILITY) is not True:
            return ReasonCode.CAPABILITY_UNAVAILABLE

    def _transform(self, request, context):
        return invoke_method(self._adapter, "compact", request, context.capabilities, kind=CallbackKind.NATIVE_COMPACTOR)


from ..plugins.execution import _register_internal_type
_register_internal_type(NativeCompactionStrategy)
