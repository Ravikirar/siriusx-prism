"""Closed typed envelopes. Never invoke arbitrary to_dict/copy/pickle hooks."""
from dataclasses import fields
from time import monotonic


class PreparationTimeout(Exception):
    def __init__(self):
        super().__init__("CALLBACK_PREPARATION_TIMEOUT")


def _types():
    from ..contracts import RequestFeatures, ProviderPricing, ProviderCapabilities, PlannerPolicy, StrategyEstimate, PlannerDecision
    from ..evaluation import EvaluationResult, SemanticCheck
    from ..post_execution import ExecutionObservation, RevisedEconomics
    from ..tokenization import TokenCount
    from ..strategies.semantic_compression import CompressorOutput
    from ..strategies.base import (TransformationResult, ExecutionContext, ChunkPermissions,
        StrategyExecutionResult, ExecutionDiagnostics, PreconditionResult)
    from ..structure import StructureConfig
    from ..tool_integrity import ToolProtocol
    from ..analyzer import AnalysisContext

    from .models import PluginFailure
    types: dict[str, type] = {cls.__name__: cls for cls in (RequestFeatures, ProviderPricing, ProviderCapabilities,
        PlannerPolicy, StrategyEstimate, EvaluationResult, SemanticCheck, ExecutionObservation,
        TokenCount, CompressorOutput, TransformationResult, PlannerDecision, ExecutionContext,
        ChunkPermissions, StructureConfig, ToolProtocol, AnalysisContext, StrategyExecutionResult, ExecutionDiagnostics,
        RevisedEconomics, PluginFailure, PreconditionResult)}
    import sys
    from types import ModuleType
    security = sys.modules.get('siriusx_optimizer.gateway.security')
    if type(security) is ModuleType:
        decision = vars(security).get('SecurityDecision')
        if type(decision) is type:
            types['SecurityDecision'] = decision
    return types


def _enum_types():
    from ..enums import Strategy, QualityStatus, CacheImpact, ReasonCode, PrivacyStatus, FallbackAction
    from ..evaluation import SemanticSummary, CheckCode
    from ..strategies.base import ExecutionWarning, ExecutionCode
    from .models import PluginCode, PluginType, DurationBucket
    return {cls.__name__: cls for cls in (Strategy, QualityStatus, CacheImpact, ReasonCode, PrivacyStatus,
        FallbackAction, SemanticSummary, CheckCode, ExecutionWarning, ExecutionCode, PluginCode, PluginType, DurationBucket)}


def pack(value, deadline=None, *, _depth=0, _budget=None):
    if deadline is not None and monotonic() >= deadline:
        raise PreparationTimeout()
    if _budget is None:
        _budget = [0]
    _budget[0] += 1
    if _depth > 128 or _budget[0] > 1_000_000:
        raise ValueError("Callback structure exceeds limit")
    def child(item):
        return pack(item, deadline, _depth=_depth + 1, _budget=_budget)
    if value is None or any(type(value) is cls for cls in (str, bool, int, float)):
        if type(value) is str and len(value) > 16 * 1024 * 1024:
            raise ValueError("Callback value exceeds limit")
        if type(value) is int and value.bit_length() > 128:
            raise ValueError("Callback number exceeds limit")
        return {"tag": "plain", "value": value}
    if type(value) is list or type(value) is tuple:
        if len(value) > 1_000_000:
            raise ValueError("Callback sequence exceeds limit")
        return {"tag": "tuple" if type(value) is tuple else "list", "value": [child(item) for item in value]}
    if type(value) is dict:
        if len(value) > 1_000_000 or any(type(key) is not str for key in value):
            raise ValueError("Plain callback fields required")
        return {"tag": "dict", "value": {key: child(item) for key, item in value.items()}}
    if any(type(value) is cls for cls in _types().values()):
        # Exact fields only. Even a corrupted nested Contract cannot invoke an
        # overridden to_dict/property/serializer in the parent process.
        return {"tag": "dataclass", "type": type(value).__name__,
            "value": {item.name: child(object.__getattribute__(value, item.name)) for item in fields(value)}}
    if any(type(value) is cls for cls in _enum_types().values()):
        return {"tag": "enum", "type": type(value).__name__, "value": value.value}
    from uuid import UUID
    from decimal import Decimal
    if type(value) is UUID:
        return {'tag': 'uuid', 'value': str(value)}
    if type(value) is Decimal:
        if not value.is_finite() or len(value.as_tuple().digits) > 128:
            raise ValueError('Invalid callback number')
        return {'tag': 'decimal', 'value': str(value)}
    from ..tokenization import HeuristicTokenCounter
    if type(value) is HeuristicTokenCounter:
        return {"tag": "internal", "type": "HeuristicTokenCounter"}
    if type(value) is frozenset and all(type(item) is int for item in value):
        return {"tag": "indices", "value": [child(item) for item in sorted(value)]}
    raise ValueError("Unsupported callback value")


def unpack(envelope):
    if type(envelope) is not dict or type(envelope.get("tag")) is not str:
        raise ValueError("Invalid callback envelope")
    tag, value = envelope["tag"], envelope.get("value")
    if tag == 'uuid' and type(value) is str:
        from uuid import UUID
        return UUID(value)
    if tag == 'decimal' and type(value) is str and len(value) <= 256:
        from decimal import Decimal
        return Decimal(value)
    if tag == "callback" and set(envelope) == {"tag", "value", "counters"}:
        return unpack(value)
    if tag == "plain":
        if value is not None and type(value) not in (str, bool, int, float):
            raise ValueError("Invalid primitive")
        return value
    if tag in {"tuple", "list"} and type(value) is list:
        result = [unpack(item) for item in value]
        return tuple(result) if tag == "tuple" else result
    if tag == "indices" and type(value) is list:
        return frozenset(unpack(item) for item in value)
    if tag == "internal" and envelope.get("type") == "HeuristicTokenCounter":
        from ..tokenization import HeuristicTokenCounter
        return HeuristicTokenCounter()
    if tag == "dict" and type(value) is dict:
        return {key: unpack(item) for key, item in value.items()}
    if tag in {"contract", "dataclass"} and type(value) is dict:
        cls = _types().get(envelope.get("type"))
        if cls is None:
            raise ValueError("Unknown callback result type")
        from ..contracts import Contract
        if tag == "contract" and issubclass(cls, Contract):
            return cls.from_dict(value)
        if tag == "dataclass":
            return cls(**{key: unpack(item) for key, item in value.items()})
    if tag == "enum":
        cls = _enum_types().get(envelope.get("type"))
        if cls is not None:
            return cls(value)
    raise ValueError("Invalid callback result")
