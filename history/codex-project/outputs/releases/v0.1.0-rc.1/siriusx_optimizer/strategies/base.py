"""Planner-selected, ephemeral execution. Raw results are never telemetry."""
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import StrEnum
import math
from time import perf_counter
from typing import Protocol, runtime_checkable
from collections import Counter
from ..ephemeral_index import unit_key

from ..contracts import Contract, LOSSY_STRATEGIES, PlannerDecision, PlannerPolicy, ProviderCapabilities, ProviderPricing, RequestFeatures
from ..enums import PrivacyStatus, QualityStatus, ReasonCode, Strategy
from ..strategy_estimator import StrategyProjection, estimate_strategy
from ..structure import StructureConfig, inspect_structure
from ..tokenization import HeuristicTokenCounter, TokenCount, TokenCounter
from ..post_execution import ExecutionObservation, RevisedEconomics, revalidate_economics
from ..tool_integrity import validate_tool_chains, validate_tool_transform, ToolProtocol
from ..tool_integrity import tool_chain_failure
from ..evaluation import EvaluationResult
from ..plugins.models import PluginFailure, ExecutionKind, PluginType
from ..plugins.supervisor import PluginExecutionError
from ..plugins.execution import invoke_method, is_internal_strategy
from ..plugins.registration import CallbackKind
from ..plugins.execution import in_supervised_worker


class ExecutionCode(StrEnum):
    COMPLETED = "COMPLETED"
    NO_CHANGE = "NO_CHANGE"
    PRECONDITION_FAILED = "PRECONDITION_FAILED"
    EXECUTION_FAILED = "EXECUTION_FAILED"


class ExecutionWarning(StrEnum):
    TOKEN_COUNT_ESTIMATED = "TOKEN_COUNT_ESTIMATED"
    NO_CHANGE = "NO_CHANGE"
    EVALUATION_REQUIRED = "EVALUATION_REQUIRED"


@dataclass(frozen=True, slots=True, kw_only=True)
class ExecutionDiagnostics(Contract):
    strategy: Strategy
    code: ExecutionCode
    failure_reason: ReasonCode | None = None
    removed_context_units: int = 0
    estimated_input_tokens: int | None = None
    tokenizer_confidence: float | None = None
    tokenizer_exact: bool = False
    revised_economics: RevisedEconomics | None = None
    plugin_failure: PluginFailure | None = None

    def __post_init__(self):
        Contract.__post_init__(self)
        if self.revised_economics is not None:
            self.revised_economics.__post_init__()
        failed = self.code in {ExecutionCode.PRECONDITION_FAILED, ExecutionCode.EXECUTION_FAILED}
        if failed != (self.failure_reason is not None):
            raise ValueError("Execution status requires matching failure metadata")
        if self.tokenizer_exact and (self.tokenizer_confidence != 1 or self.estimated_input_tokens is None):
            raise ValueError("Exact token metadata required")
        if not self.tokenizer_exact and self.tokenizer_confidence == 1:
            raise ValueError("Estimated counts cannot claim exact confidence")


@dataclass(frozen=True, slots=True, kw_only=True)
class StrategyExecutionResult:
    """Caller-owned raw output; no serialization/persistence API. Success means
    transformation completed, NOT authorization to send it. Evaluate before use.
    """
    success: bool
    transformed_request: dict | None = field(repr=False)
    actual_input_tokens: int | None
    execution_latency_ms: float
    warnings: tuple[ExecutionWarning, ...]
    diagnostics: ExecutionDiagnostics
    observation: ExecutionObservation = ExecutionObservation()
    evaluation_result: EvaluationResult | None = None

    def __post_init__(self):
        if type(self.success) is not bool or type(self.diagnostics) is not ExecutionDiagnostics:
            raise ValueError("Invalid execution result")
        self.diagnostics.__post_init__()
        if type(self.observation) is not ExecutionObservation:
            raise ValueError("Typed execution observation required")
        self.observation.__post_init__()
        if self.evaluation_result is not None:
            if type(self.evaluation_result) is not EvaluationResult:
                raise ValueError("Typed evaluation result required")
            self.evaluation_result.__post_init__()
        if type(self.execution_latency_ms) not in (int, float) or not math.isfinite(self.execution_latency_ms) or self.execution_latency_ms < 0:
            raise ValueError("Invalid execution latency")
        if type(self.warnings) is not tuple or any(type(w) is not ExecutionWarning for w in self.warnings):
            raise ValueError("Fixed execution warnings required")
        if self.success:
            if type(self.transformed_request) is not dict or self.diagnostics.failure_reason is not None:
                raise ValueError("Successful transformation required")
        elif self.transformed_request is not None or self.actual_input_tokens is not None or self.diagnostics.failure_reason is None:
            raise ValueError("Failed execution cannot return content")
        if self.actual_input_tokens is not None and (type(self.actual_input_tokens) is not int or self.actual_input_tokens < 0 or
                not self.diagnostics.tokenizer_exact or self.actual_input_tokens != self.diagnostics.estimated_input_tokens):
            raise ValueError("Actual tokens require an exact request counter")
        if self.success and self.diagnostics.tokenizer_exact and self.actual_input_tokens is None:
            raise ValueError("Exact request count must be exposed")


@dataclass(frozen=True, slots=True, kw_only=True)
class PreconditionResult(Contract):
    allowed: bool
    reason_code: ReasonCode | None = None

    def __post_init__(self):
        Contract.__post_init__(self)
        if self.allowed == (self.reason_code is not None):
            raise ValueError("Invalid precondition result")


@dataclass(frozen=True, slots=True, kw_only=True)
class ChunkPermissions:
    """Trusted adapter authorizations, never inferred from customer text.

    Indices refer to the original retrieved_documents array for this call.
    Protected indices override every removal/compression permission.
    """
    deduplicate_indices: frozenset[int] = frozenset()
    prune_indices: frozenset[int] = frozenset()
    compress_indices: frozenset[int] = frozenset()
    protected_indices: frozenset[int] = frozenset()

    def __post_init__(self):
        for values in (self.deduplicate_indices, self.prune_indices, self.compress_indices, self.protected_indices):
            if type(values) is not frozenset or any(type(i) is not int or i < 0 for i in values):
                raise ValueError("Trusted chunk indices required")


@runtime_checkable
class RequestTokenCounter(Protocol):
    """Trusted provider-aware counter including full request framing. No retention."""
    def count_request(self, request: dict, capabilities: ProviderCapabilities) -> TokenCount: ...


@dataclass(frozen=True, slots=True, kw_only=True)
class ExecutionContext:
    decision: PlannerDecision
    features: RequestFeatures
    pricing: ProviderPricing
    capabilities: ProviderCapabilities
    policy: PlannerPolicy
    destination_route_allowed: bool
    chunk_permissions: ChunkPermissions = ChunkPermissions()
    token_counter: TokenCounter = field(default_factory=HeuristicTokenCounter, repr=False)
    request_token_counter: RequestTokenCounter | None = field(default=None, repr=False)
    structure_config: StructureConfig = StructureConfig()
    destination_pricing: ProviderPricing | None = None
    destination_capabilities: ProviderCapabilities | None = None
    destination_supports_structured_output: bool = False
    tool_protocol: ToolProtocol = ToolProtocol()

    def __post_init__(self):
        for value, expected in ((self.decision, PlannerDecision), (self.features, RequestFeatures),
                (self.pricing, ProviderPricing), (self.capabilities, ProviderCapabilities), (self.policy, PlannerPolicy),
                (self.chunk_permissions, ChunkPermissions), (self.structure_config, StructureConfig)):
            if type(value) is not expected:
                raise ValueError("Typed execution metadata required")
        if type(self.destination_route_allowed) is not bool or type(self.destination_supports_structured_output) is not bool:
            raise ValueError("Explicit destination capability and route flags required")
        if type(self.tool_protocol) is not ToolProtocol:
            raise ValueError("Typed tool protocol required")
        self.tool_protocol.__post_init__()
        if (self.destination_pricing is None) != (self.destination_capabilities is None):
            raise ValueError("Destination pricing and capabilities required together")
        if self.destination_pricing is not None and (type(self.destination_pricing) is not ProviderPricing or type(self.destination_capabilities) is not ProviderCapabilities):
            raise ValueError("Typed destination configuration required")


@dataclass(frozen=True, slots=True, kw_only=True)
class TransformationResult:
    """Ephemeral adapter output with measured metadata, never serialized."""
    request: dict = field(repr=False)
    observation: ExecutionObservation = ExecutionObservation()


def clone_payload(value, depth=0, active=None):
    """Copy only plain JSON-like input; no custom copy hooks, hashes, or storage."""
    if depth > 64:
        raise ValueError("Unsupported request structure")
    if active is None:
        active = set()
    if type(value) in (dict, list):
        marker = id(value)
        if marker in active:
            raise ValueError("Unsupported request structure")
        active.add(marker)
        try:
            if type(value) is list:
                return [clone_payload(item, depth + 1, active) for item in value]
            if any(type(key) is not str for key in value):
                raise ValueError("Unsupported request structure")
            return {key: clone_payload(item, depth + 1, active) for key, item in value.items()}
        finally:
            active.remove(marker)
    if value is None or type(value) in (str, bool, int):
        return value
    if type(value) is float and math.isfinite(value):
        return value
    raise ValueError("Unsupported request structure")


def protected_chunk(document, index, permissions):
    return index in permissions.protected_indices or any(document.get(key) is True for key in ("protected", "static", "required")) or any(
        bool(document.get(key)) for key in ("provenance", "protected_entities", "protected_anchors"))


def _prefix_messages(request):
    result = []
    for message in request["messages"]:
        static = message.get("static", message["role"] in {"system", "developer"})
        if not static or message["role"] == "tool" or "tool_calls" in message or type(message["content"]) is list:
            break
        result.append(message)
    return result


def matching_estimates(context):
    """Bind execution to the selected decision's normalized economic metadata."""
    d, f = context.decision, context.features
    return tuple(e for e in d.considered_strategies if e.strategy is d.selected_strategy and
        (e.target_provider or f.provider, e.target_model or f.target_model) == (d.target_provider, d.target_model) and
        e.expected_net_value_usd == d.expected_net_value_usd and e.estimated_total_cost_usd == d.expected_cost_after_usd and
        e.estimated_added_latency_ms == d.expected_added_latency_ms and e.confidence == d.quality_confidence and
        e.estimated_quality_failure_probability == d.quality_risk)


def verify_transform(original, transformed, context, strategy):
    """Enforce the small transformation surface independently of adapter code."""
    allowed = {"retrieved_documents"}
    if strategy is Strategy.NATIVE_COMPACTION:
        allowed.add("messages")
    if strategy is Strategy.MODEL_ROUTE:
        allowed = {"model", "provider"}
    if strategy in {Strategy.NO_OP, Strategy.CACHE_ALIGN}:
        allowed = set()
    if set(transformed) - set(original) - ({"model"} if strategy is Strategy.MODEL_ROUTE else set()):
        raise ValueError("Unexpected transformed fields")
    if any(key not in transformed or transformed[key] != value for key, value in original.items() if key not in allowed):
        raise ValueError("Protected request structure changed")
    prefix = _prefix_messages(original)
    if transformed["messages"][:len(prefix)] != prefix:
        raise ValueError("Protected prefix changed")
    before = original.get("retrieved_documents", [])
    after = transformed.get("retrieved_documents", [])
    before_counts = Counter(unit_key(document) for document in before)
    after_counts = Counter(unit_key(document) for document in after)
    for index, document in enumerate(before):
        if protected_chunk(document, index, context.chunk_permissions) and after_counts[unit_key(document)] < before_counts[unit_key(document)]:
            raise ValueError("Protected context changed")
    if strategy is Strategy.NATIVE_COMPACTION:
        latest = next((m for m in reversed(original["messages"]) if m["role"] == "user"), None)
        latest_after = next((m for m in reversed(transformed["messages"]) if m["role"] == "user"), None)
        if latest != latest_after:
            raise ValueError("Current user request changed")


class BaseStrategy(ABC):
    """All selection belongs to plan_request; execute requires its typed decision."""
    strategy: Strategy
    exception_reason = ReasonCode.OPTIMIZER_FAILED
    execution_kind = ExecutionKind.TRUSTED_FAST_SYNC

    def estimate(self, features, pricing, capabilities, policy, projection: StrategyProjection, *,
                 target_pricing=None, target_capabilities=None):
        if not is_internal_strategy(self) and not in_supervised_worker():
            from ..plugins.execution import _reject
            from ..plugins.models import PluginCode
            _reject(PluginCode.CALLBACK_NOT_ISOLATABLE)
        if type(projection) is not StrategyProjection or projection.strategy is not self.strategy:
            raise ValueError("Projection must match strategy implementation")
        return estimate_strategy(features, pricing, capabilities, policy, projection,
            target_pricing=target_pricing, target_capabilities=target_capabilities)

    def _common_preconditions(self, request, context):
        if type(context) is not ExecutionContext or type(request) is not dict:
            raise ValueError("Typed context and request object required")
        context.__post_init__()
        context.decision.__post_init__()
        context.features.__post_init__()
        context.policy.__post_init__()
        f, d, p = context.features, context.decision, context.policy
        if f.privacy_status is not PrivacyStatus.ALLOWED or d.privacy_status is not PrivacyStatus.ALLOWED:
            return ReasonCode.PRIVACY_POLICY_BLOCKED
        if not f.original_route_allowed or not context.destination_route_allowed or not d.original_route_allowed or not d.destination_route_allowed:
            return ReasonCode.PROVIDER_ROUTE_FORBIDDEN
        if d.selected_strategy is not self.strategy or f.user_bypass:
            return ReasonCode.POLICY_RESTRICTED
        optimization = request.get("optimization", {})
        if type(optimization) is not dict or any(key in optimization and type(optimization[key]) is not bool for key in
                ("bypass", "high_stakes", "allow_semantic_compression", "allow_model_routing")):
            return ReasonCode.POLICY_RESTRICTED
        if optimization.get("bypass") is True:
            return ReasonCode.POLICY_RESTRICTED
        permission = {Strategy.SEMANTIC_COMPRESSION: "allow_semantic_compression", Strategy.MODEL_ROUTE: "allow_model_routing"}.get(self.strategy)
        if permission is not None and optimization.get(permission) is not True:
            return ReasonCode.POLICY_RESTRICTED
        if (f.provider, f.target_model) != (context.pricing.provider, context.pricing.model) or (f.provider, f.target_model) != (context.capabilities.provider, context.capabilities.model):
            return ReasonCode.CAPABILITY_UNAVAILABLE
        if self.strategy is not Strategy.MODEL_ROUTE and (d.target_provider, d.target_model) != (f.provider, f.target_model):
            return ReasonCode.PROVIDER_ROUTE_FORBIDDEN
        if request.get("model", f.target_model) != f.target_model or request.get("provider", f.provider) != f.provider:
            return ReasonCode.PROVIDER_ROUTE_FORBIDDEN
        if self.strategy is not Strategy.NO_OP:
            if not matching_estimates(context):
                return ReasonCode.POLICY_RESTRICTED
            percent = 0 if d.expected_cost_before_usd == 0 else d.expected_net_value_usd / d.expected_cost_before_usd * 100
            if d.expected_net_value_usd <= 0 or d.expected_net_value_usd < p.minimum_net_saving_usd or percent < p.minimum_net_saving_percent:
                return ReasonCode.NET_VALUE_BELOW_MARGIN
            if d.expected_added_latency_ms > p.max_added_latency_ms:
                return ReasonCode.LATENCY_BUDGET_EXCEEDED
        if self.strategy in LOSSY_STRATEGIES:
            if d.quality_status is not QualityStatus.PASS or d.quality_confidence is None or d.quality_confidence < p.minimum_quality_confidence:
                return ReasonCode.QUALITY_BELOW_FLOOR
            lossless_native = self.strategy is Strategy.NATIVE_COMPACTION and all(e.native_compaction_lossless for e in matching_estimates(context))
            if (f.high_stakes or optimization.get("high_stakes") is True) and not lossless_native and not p.allow_high_stakes_lossy_optimization:
                return ReasonCode.POLICY_RESTRICTED
        clone_payload(request)
        structure = inspect_structure(request, context.token_counter, context.structure_config)
        if (structure.input_tokens, structure.stable_tokens, structure.image_count, structure.retrieved_document_count) != (
                f.original_input_tokens, f.stable_prefix_tokens, f.image_count, f.retrieved_document_count):
            return ReasonCode.POLICY_RESTRICTED
        docs = request.get("retrieved_documents", [])
        for document in docs:
            if any(key in document and type(document[key]) is not bool for key in ("protected", "static", "required")):
                return ReasonCode.POLICY_RESTRICTED
        for key in ("max_tokens", "max_output_tokens", "max_completion_tokens"):
            if key in request and (type(request[key]) is not int or request[key] <= 0):
                return ReasonCode.POLICY_RESTRICTED
        for indices in (context.chunk_permissions.deduplicate_indices, context.chunk_permissions.prune_indices,
                        context.chunk_permissions.compress_indices, context.chunk_permissions.protected_indices):
            if any(i >= len(docs) for i in indices):
                return ReasonCode.POLICY_RESTRICTED
        return None

    def validate_preconditions(self, request, context) -> PreconditionResult:
        try:
            if not is_internal_strategy(self) and not in_supervised_worker():
                return PreconditionResult(allowed=False, reason_code=ReasonCode.OPTIMIZER_FAILED)
            reason = invoke_method(self, "_common_preconditions", request, context)
            if reason is None:
                reason = invoke_method(self, "_strategy_preconditions", request, context)
            if reason is None and not validate_tool_chains(request, context.tool_protocol).valid:
                reason = ReasonCode.QUALITY_BELOW_FLOOR
            result = PreconditionResult(allowed=reason is None, reason_code=reason)
        except Exception as error:
            from ..plugins.execution import raise_if_routing_stop
            raise_if_routing_stop(error)
            result = PreconditionResult(allowed=False, reason_code=ReasonCode.OPTIMIZER_FAILED)
        return result

    def _strategy_preconditions(self, request, context):
        return None

    def _postconditions(self, request, context, count):
        return None

    @abstractmethod
    def _transform(self, request, context): ...

    def execute(self, request, context) -> StrategyExecutionResult:
        start = perf_counter()
        if not is_internal_strategy(self) and not in_supervised_worker():
            from ..plugins.models import PluginCode, failure
            strategy = context.decision.selected_strategy if type(context) is ExecutionContext else Strategy.NO_OP
            return StrategyExecutionResult(success=False, transformed_request=None, actual_input_tokens=None,
                execution_latency_ms=0, warnings=(), diagnostics=ExecutionDiagnostics(strategy=strategy,
                    code=ExecutionCode.EXECUTION_FAILED, failure_reason=ReasonCode.OPTIMIZER_FAILED,
                    plugin_failure=failure(PluginCode.CALLBACK_NOT_ISOLATABLE, PluginType.EXTENSION, 0).failure))
        plugin_failure = None
        precondition = invoke_method(self, "validate_preconditions", request, context)
        if not precondition.allowed:
            return BaseStrategy._failure(self, start, ExecutionCode.PRECONDITION_FAILED, precondition.reason_code)
        try:
            # Every hook receives a detached copy, never the caller's request.
            work = clone_payload(request)
            transformed = invoke_method(self, "_transform", work, context)
            observation = ExecutionObservation()
            if type(transformed) is TransformationResult:
                observation = transformed.observation
                observation.__post_init__()
                transformed = transformed.request
            transformed = clone_payload(transformed)
            if type(transformed) is not dict:
                raise ValueError("Request object required")
            if not validate_tool_transform(request, transformed, context.tool_protocol):
                return BaseStrategy._failure(self, start, ExecutionCode.EXECUTION_FAILED, ReasonCode.QUALITY_BELOW_FLOOR)
            verify_transform(request, transformed, context, self.strategy)
            metadata = inspect_structure(transformed, context.token_counter, context.structure_config)
            destination = context.destination_capabilities if self.strategy is Strategy.MODEL_ROUTE else context.capabilities
            count = TokenCount(estimated_token_count=metadata.input_tokens, tokenizer_confidence=metadata.tokenizer_confidence, exact=False)
            if context.request_token_counter is not None:
                count = invoke_method(context.request_token_counter, "count_request", transformed, destination, kind=CallbackKind.REQUEST_COUNTER)
                if type(count) is not TokenCount:
                    raise ValueError("Typed request token count required")
                count.__post_init__()
            output_limit = max([context.features.estimated_output_tokens] + [request[key] for key in
                ("max_tokens", "max_output_tokens", "max_completion_tokens") if key in request])
            if count.estimated_token_count + output_limit > destination.context_window:
                return BaseStrategy._failure(self, start, ExecutionCode.EXECUTION_FAILED, ReasonCode.TOKEN_LIMIT_EXCEEDED)
            postcondition = invoke_method(self, "_postconditions", transformed, context, count)
            if postcondition is not None:
                return BaseStrategy._failure(self, start, ExecutionCode.EXECUTION_FAILED, postcondition)
            elapsed = (perf_counter() - start) * 1000
            if self.strategy is not Strategy.NO_OP and elapsed > context.policy.max_added_latency_ms:
                return BaseStrategy._failure(self, start, ExecutionCode.EXECUTION_FAILED, ReasonCode.LATENCY_BUDGET_EXCEEDED)
            revised = None
            if self.strategy is not Strategy.NO_OP:
                revised = revalidate_economics(request, transformed, context, metadata, count, elapsed, observation)
            changed = transformed != request or tuple(transformed) != tuple(request)
            # NO_OP promises identity, including nested arrays and object order.
            if self.strategy is Strategy.NO_OP or not changed:
                transformed = request
            warnings = (() if count.exact else (ExecutionWarning.TOKEN_COUNT_ESTIMATED,)) + (
                (ExecutionWarning.EVALUATION_REQUIRED,) if changed else (ExecutionWarning.NO_CHANGE,))
            return StrategyExecutionResult(success=True, transformed_request=transformed,
                actual_input_tokens=count.estimated_token_count if count.exact else None,
                execution_latency_ms=(perf_counter() - start) * 1000, warnings=warnings, observation=observation,
                diagnostics=ExecutionDiagnostics(strategy=self.strategy, code=ExecutionCode.COMPLETED if changed else ExecutionCode.NO_CHANGE,
                    removed_context_units=max(0, len(request.get("retrieved_documents", [])) - len(transformed.get("retrieved_documents", []))),
                    estimated_input_tokens=count.estimated_token_count, tokenizer_confidence=count.tokenizer_confidence, tokenizer_exact=count.exact,
                    revised_economics=revised))
        except PluginExecutionError as error:
            plugin_failure = error.metadata
        except Exception as error:
            from ..plugins.execution import raise_if_routing_stop
            raise_if_routing_stop(error)
        # No underlying exception text, chains, or stack frames leave execution.
        return BaseStrategy._failure(self, start, ExecutionCode.EXECUTION_FAILED, self.exception_reason, plugin_failure=plugin_failure)

    def _failure(self, start, code, reason, revised=None, plugin_failure=None):
        return StrategyExecutionResult(success=False, transformed_request=None, actual_input_tokens=None,
            execution_latency_ms=(perf_counter() - start) * 1000, warnings=(),
            diagnostics=ExecutionDiagnostics(strategy=self.strategy, code=code, failure_reason=reason, revised_economics=revised, plugin_failure=plugin_failure),
            evaluation_result=tool_chain_failure() if reason is ReasonCode.QUALITY_BELOW_FLOOR else None)
