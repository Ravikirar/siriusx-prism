"""Adapters for the existing plugin interfaces; all data stays in ephemeral IPC."""
from types import FunctionType
from typing import NoReturn
from ..contracts import StrategyEstimate
from ..evaluation import EvaluationResult
from ..post_execution import ExecutionObservation
from ..strategies.base import TransformationResult
from ..strategies.semantic_compression import CompressorOutput
from ..tokenization import TokenCount
from .models import ExecutionKind, PluginCode, PluginSpec, failure
from .supervisor import PluginExecutionError, PluginSupervisor


def classify_execution(value, *, trusted_local=False):
    # Metadata inspection must never resolve user-controlled descriptors.
    if type(value) is FunctionType and value.__code__.co_flags & 0x80:
        return ExecutionKind.NATIVE_ASYNC
    if trusted_local:
        return ExecutionKind.TRUSTED_FAST_SYNC
    return ExecutionKind.BLOCKING_SYNC


class IsolatedBinding:
    execution_kind = ExecutionKind.BLOCKING_SYNC
    def __init__(self, supervisor, spec):
        if type(supervisor) is not PluginSupervisor or type(spec) is not PluginSpec:
            raise ValueError("Trusted supervisor and plugin specification required")
        self.supervisor, self.spec = supervisor, spec

    def _invoke(self, value):
        if type(self.supervisor) is not PluginSupervisor or type(self.spec) is not PluginSpec:
            IsolatedBinding._invalid(self)
        return PluginSupervisor.invoke(self.supervisor, self.spec, value)

    def _invalid(self) -> NoReturn:
        raise PluginExecutionError(failure(PluginCode.INVALID_RESULT, self.spec.plugin_type, 0).failure)


class IsolatedCompressor(IsolatedBinding):
    def compress(self, chunks):
        value = self._invoke({"chunks": list(chunks)})
        try:
            if type(value) is not dict or set(value) - {"chunks", "observation"} or type(value.get("chunks")) is not list or any(type(text) is not str for text in value["chunks"]):
                raise ValueError("Invalid compressor result")
            return CompressorOutput(chunks=tuple(value["chunks"]), observation=ExecutionObservation.from_dict(value.get("observation", {})))
        except Exception:
            pass
        self._invalid()


class IsolatedNativeAdapter(IsolatedBinding):
    def supports(self, capabilities):
        # Capability declaration is local metadata, not another blocking hook.
        return capabilities.supports_native_compaction
    def compact(self, request, capabilities):
        value = self._invoke({"request": request, "capabilities": capabilities.to_dict()})
        try:
            if type(value) is not dict or set(value) - {"request", "observation"} or type(value.get("request")) is not dict:
                raise ValueError("Invalid native result")
            return TransformationResult(request=value["request"], observation=ExecutionObservation.from_dict(value.get("observation", {})))
        except Exception:
            pass
        self._invalid()


class IsolatedEvaluator(IsolatedBinding):
    def evaluate(self, original, optimized, strategy):
        value = self._invoke({"original":original, "optimized":optimized, "strategy":strategy.value})
        try:
            return EvaluationResult.from_dict(value)
        except Exception:
            pass
        self._invalid()


class IsolatedCandidateSource(IsolatedBinding):
    def __call__(self, features, pricing, capabilities, policy):
        value = self._invoke({"features":features.to_dict(), "pricing":pricing.to_dict(),
            "capabilities":capabilities.to_dict(), "policy":policy.to_dict()})
        try:
            if type(value) is not list: raise ValueError("Invalid candidate result")
            return tuple(StrategyEstimate.from_dict(item) for item in value)
        except Exception:
            pass
        self._invalid()


class IsolatedRequestCounter(IsolatedBinding):
    def count_request(self, request, capabilities):
        value = self._invoke({"request":request, "capabilities":capabilities.to_dict()})
        try:
            if type(value) is not dict: raise ValueError("Invalid count result")
            return TokenCount(**value)
        except Exception:
            pass
        self._invalid()


from .execution import _register_internal_type
_register_internal_type(IsolatedCompressor)
_register_internal_type(IsolatedNativeAdapter)
_register_internal_type(IsolatedEvaluator)
_register_internal_type(IsolatedCandidateSource)
_register_internal_type(IsolatedRequestCounter)
