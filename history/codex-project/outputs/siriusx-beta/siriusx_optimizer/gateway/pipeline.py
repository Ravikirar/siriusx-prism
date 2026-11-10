"""Content-ephemeral orchestration with explicit privacy gates before dispatch."""
from dataclasses import dataclass, field, replace
import json
from typing import Protocol, cast
from time import perf_counter
from threading import Event
from ..analyzer import AnalysisContext, AnalysisError, analyze_request
from ..contracts import PlannerPolicy, StrategyEstimate, PlannerDecision, RequestFeatures
from ..enums import FallbackAction, ReasonCode, Strategy
from ..evaluation import EvaluationResult, evaluate_representation
from ..fallback import FallbackController
from ..planner import fallback_decision, plan_request
from ..strategies import (BaseStrategy, CacheAlignStrategy, ChunkPermissions, DeduplicateStrategy, ExecutionContext,
    ModelRouteStrategy, NativeCompactionStrategy, NoOpStrategy, PruneContextStrategy, SemanticCompressionStrategy)
from ..structure import StructureConfig
from ..tokenization import HeuristicTokenCounter
from ..tokenization import TokenCount
from ..structure import inspect_structure
from ..tool_integrity import validate_tool_chains, validate_tool_transform, tool_chain_failure, ToolProtocol
from ..post_execution import revalidate_economics
from ..strategies.base import clone_payload, verify_transform, StrategyExecutionResult
from ..strategies.semantic_compression import IdentityCompressor
from ..numeric import validate_json_numbers
from .providers import GatewayProviders, ProviderRoute
from .security import GatewayCode, GatewayError, SecurityGuard, checked_security
from .budgets import ExecutionBudgets, CURRENT, stage_scope, budgeted_prepare
from ..plugins.adapters import classify_execution
from ..plugins.models import PluginFailure
from ..plugins.supervisor import PluginExecutionError, PluginSupervisor
from ..plugins.execution import invoke_method, invoke_callback, is_isolated_binding, is_internal_strategy
from ..plugins.registration import CallbackKind


_REVIEWED_ANALYZER = analyze_request


class CandidateSource(Protocol):
    def __call__(self, features, pricing, capabilities, policy) -> tuple[StrategyEstimate, ...]: ...


class RequestEvaluator(Protocol):
    """Synchronous extension; supervised isolation and no retention required."""
    def evaluate(self, original: dict, optimized: dict, strategy: Strategy) -> EvaluationResult: ...


class ConservativeRequestEvaluator:
    def evaluate(self, original, optimized, strategy):
        # Intentional model/provider identity changes are not content changes.
        before = {k: v for k, v in original.items() if strategy is not Strategy.MODEL_ROUTE or k not in {"model", "provider"}}
        after = {k: v for k, v in optimized.items() if strategy is not Strategy.MODEL_ROUTE or k not in {"model", "provider"}}
        return evaluate_representation(json.dumps(before, ensure_ascii=False, sort_keys=True, allow_nan=False),
            json.dumps(after, ensure_ascii=False, sort_keys=True, allow_nan=False))


@dataclass(frozen=True, slots=True, kw_only=True)
class PreparedRequest:
    """Active-request raw body, never telemetry or persistent application state."""
    body: bytes = field(repr=False)
    original_route: ProviderRoute
    route: ProviderRoute
    stream: bool
    plugin_failure: PluginFailure | None = None


def _strategy_identity(value):
    # Class namespaces are inspected without invoking strategy properties.
    from abc import ABCMeta
    cls = type(value)
    if type(cls) is not type and type(cls) is not ABCMeta:
        raise ValueError("Typed strategy identity required")
    for base in type.__getattribute__(cls, "__mro__"):
        namespace = type.__getattribute__(base, "__dict__")
        if "strategy" in namespace:
            identity = namespace["strategy"]
            if type(identity) is Strategy:
                return identity
            break
    raise ValueError("Typed strategy identity required")


class GatewayPipeline:
    def __init__(self, providers: GatewayProviders, security: SecurityGuard, policy: PlannerPolicy, *,
            candidates: CandidateSource | None = None, executors: tuple[BaseStrategy, ...] | None = None,
            evaluator: RequestEvaluator | None = None, chunk_permissions: ChunkPermissions = ChunkPermissions(),
            token_counter=None, structure_config: StructureConfig = StructureConfig(), estimated_output_tokens: int = 512,
            estimated_cache_hit_probability: float = 0.0, destination_supports_structured_output: bool = False,
            budgets: ExecutionBudgets = ExecutionBudgets(), tool_protocol: ToolProtocol = ToolProtocol(), request_token_counter=None,
            callback_supervisor: PluginSupervisor | None = None, plugin_warm_workers: int = 4):
        if type(providers) is not GatewayProviders or type(policy) is not PlannerPolicy or type(chunk_permissions) is not ChunkPermissions:
            raise ValueError("Typed gateway configuration required")
        AnalysisContext(estimated_output_tokens=estimated_output_tokens, estimated_cache_hit_probability=estimated_cache_hit_probability)
        if type(destination_supports_structured_output) is not bool:
            raise ValueError("Explicit structured-output capability required")
        implementations = executors if executors is not None else (NoOpStrategy(), CacheAlignStrategy(), DeduplicateStrategy(),
            PruneContextStrategy(), NativeCompactionStrategy(), SemanticCompressionStrategy(), ModelRouteStrategy())
        if type(implementations) is not tuple or any(not isinstance(item, BaseStrategy) for item in implementations) or len({_strategy_identity(item) for item in implementations}) != len(implementations):
            raise ValueError("Unique strategy implementations required")
        self.providers, self.security, self.policy = providers, security, policy
        self.candidates = candidates
        self.executors = {_strategy_identity(item): item for item in implementations}
        self.evaluator = evaluator if evaluator is not None else ConservativeRequestEvaluator()
        self.chunk_permissions = chunk_permissions
        self.token_counter = token_counter if token_counter is not None else HeuristicTokenCounter()
        self.structure_config = structure_config
        self.estimated_output_tokens = estimated_output_tokens
        self.estimated_cache_hit_probability = estimated_cache_hit_probability
        self.destination_supports_structured_output = destination_supports_structured_output
        if type(budgets) is not ExecutionBudgets:
            raise ValueError("Typed execution budgets required")
        budgets.__post_init__()
        self.budgets = budgets
        if type(tool_protocol) is not ToolProtocol:
            raise ValueError("Typed tool protocol required")
        tool_protocol.__post_init__()
        self.tool_protocol = tool_protocol
        self.request_token_counter = request_token_counter
        if callback_supervisor is not None and type(callback_supervisor) is not PluginSupervisor:
            raise ValueError("Typed callback service required")
        self.callback_supervisor = callback_supervisor if callback_supervisor is not None else PluginSupervisor()
        if type(plugin_warm_workers) is not int or not 2 <= plugin_warm_workers <= 8:
            raise ValueError("Warm worker count must be between two and eight")
        self.plugin_warm_workers = plugin_warm_workers
        self._shutting_down = Event()
        # Only known internal implementations receive implicit fast trust.
        # Classification is descriptive; execution uses the authoritative dispatcher.
        internal_types = {ConservativeRequestEvaluator, HeuristicTokenCounter, IdentityCompressor,
            NoOpStrategy, CacheAlignStrategy, DeduplicateStrategy, PruneContextStrategy,
            NativeCompactionStrategy, SemanticCompressionStrategy, ModelRouteStrategy}
        bindings = [self.candidates, self.evaluator, self.token_counter, self.request_token_counter]
        for executor in self.executors.values():
            bindings.append(executor)
            if is_internal_strategy(executor):
                bindings.extend((getattr(executor, "_compressor", None), getattr(executor, "_adapter", None)))
        self.execution_catalog = tuple(classify_execution(item, trusted_local=any(type(item) is cls for cls in internal_types))
            for item in bindings if item is not None)

    def plugin_supervisors(self):
        bindings = [self.candidates, self.evaluator, self.token_counter, self.request_token_counter]
        for executor in self.executors.values():
            if is_internal_strategy(executor):
                bindings.extend((getattr(executor, "_compressor", None), getattr(executor, "_adapter", None)))
        supervisors = {id(self.callback_supervisor): self.callback_supervisor}
        supervisors.update({id(item.supervisor):item.supervisor for item in bindings if is_isolated_binding(item)})
        return tuple(supervisors.values())

    def startup_plugins(self):
        """Move bounded worker startup out of request preparation budgets."""
        for supervisor in invoke_method(self, "plugin_supervisors"):
            supervisor.startup(warm_workers=self.plugin_warm_workers)

    def shutdown_plugins(self):
        supervisors = invoke_method(self, "plugin_supervisors")
        if supervisors:
            self._shutting_down.set()
            for supervisor in supervisors:
                supervisor.close()

    def timeout_fallback(self, tracker, raw_body):
        invoke_method(self, "preflight")
        # Before analyzer completion, validity and token limits are not yet
        # established. Stop rather than invent unavailable request metadata.
        with tracker.lock:
            features, model, stream = tracker.features, tracker.model, tracker.stream
        if model is not None:
            original = self.providers.original_route(model)
            checked_security(self.security, original.provider, original.model)
        if features is None:
            raise GatewayError(GatewayCode.OPTIMIZATION_BLOCKED, 422)
        return invoke_method(self, "_raw_fallback", features, self.providers.pricing(original), self.providers.capabilities(original),
            original, raw_body, stream, ReasonCode.EVALUATOR_FAILED if tracker.stage == "evaluator" else ReasonCode.OPTIMIZER_FAILED)

    def preflight(self):
        checked_security(self.security)
        if self._shutting_down.is_set():
            raise GatewayError(GatewayCode.OPTIMIZATION_BLOCKED, 422)

    def authorize_dispatch(self, prepared: PreparedRequest):
        invoke_method(self, "preflight")
        checked_security(self.security, prepared.original_route.provider, prepared.original_route.model)
        checked_security(self.security, prepared.route.provider, prepared.route.model)
        failed = False
        try:
            permitted = invoke_method(self.security, "permits_credential_route", prepared.original_route.provider,
                prepared.route.provider, kind=CallbackKind.SECURITY) is True
        except Exception:
            failed = True
        if failed or not permitted:
            raise GatewayError(GatewayCode.PROVIDER_ROUTE_FORBIDDEN, 403)

    def _current_features(self, features, route):
        invoke_method(self, "preflight")
        security = checked_security(self.security, route.provider, route.model)
        return replace(features, privacy_status=security.privacy_status, original_route_allowed=security.route_allowed)

    def _raw_fallback(self, features, pricing, capabilities, original, raw_body, stream, reason, plugin_failure=None):
        features = invoke_method(self, "_current_features", features, original)
        decision = fallback_decision(features, pricing, capabilities, self.policy, reason)
        if decision.fallback_action is not FallbackAction.RAW_FORWARD:
            raise GatewayError(GatewayCode.OPTIMIZATION_BLOCKED, 422)
        prepared = PreparedRequest(body=raw_body, original_route=original, route=original, stream=stream, plugin_failure=plugin_failure)
        invoke_method(self, "authorize_dispatch", prepared)
        return prepared

    @budgeted_prepare
    def prepare(self, payload: dict, raw_body: bytes, *, bypass: bool = False) -> PreparedRequest:
        optimization_start = perf_counter()
        invoke_method(self, "preflight")
        original = self.providers.original_route(payload["model"])
        security = checked_security(self.security, original.provider, original.model)
        if not validate_tool_chains(payload, self.tool_protocol).valid:
            raise GatewayError(GatewayCode.INVALID_REQUEST, 400)
        tracker = CURRENT.get()
        if tracker is not None:
            with tracker.lock:
                tracker.model, tracker.stream = original.model, payload.get("stream", False)
        capabilities = self.providers.capabilities(original)
        pricing = self.providers.pricing(original)
        features = None
        malformed = False
        try:
            with stage_scope("analyzer"):
                analyzer = _REVIEWED_ANALYZER if analyze_request is _REVIEWED_ANALYZER else None
                arguments = dict(capabilities=capabilities, policy=self.policy, token_counter=self.token_counter,
                    structure_config=self.structure_config, context=AnalysisContext(privacy_status=security.privacy_status,
                        original_route_allowed=True, user_bypass=bypass, estimated_output_tokens=self.estimated_output_tokens,
                        estimated_cache_hit_probability=self.estimated_cache_hit_probability))
                features = analyzer(payload, **arguments) if analyzer is not None else invoke_callback(analyze_request, payload, **arguments)
        except PluginExecutionError:
            raise GatewayError(GatewayCode.OPTIMIZATION_BLOCKED, 422) from None
        except AnalysisError:
            malformed = True
        if malformed:
            del payload, raw_body
            raise GatewayError(GatewayCode.INVALID_REQUEST, 400)
        features = cast(RequestFeatures, features)
        stream = payload.get("stream", False)
        if tracker is not None:
            with tracker.lock:
                tracker.features = features
        decision = None
        optimizer_failed = False
        plugin_failure = None
        try:
            # Header bypass skips estimate/executor/evaluator plugins entirely.
            with stage_scope("planner"):
                estimates = () if features.user_bypass or self.candidates is None else invoke_method(self.candidates,
                    "__call__", features, pricing, capabilities, self.policy, kind=CallbackKind.CANDIDATE)
                decision = plan_request(features, pricing, capabilities, self.policy, estimates)
        except GatewayError:
            raise  # Explicit privacy/routing stops can never become optimizer fallback.
        except PluginExecutionError as error:
            optimizer_failed = True
            plugin_failure = error.metadata
        except Exception:
            optimizer_failed = True
        if optimizer_failed:
            return invoke_method(self, "_raw_fallback", features, pricing, capabilities, original, raw_body, stream, ReasonCode.OPTIMIZER_FAILED, plugin_failure)
        decision = cast(PlannerDecision, decision)
        if decision.selected_strategy is Strategy.STOP:
            code = GatewayCode.PRIVACY_POLICY_BLOCKED if decision.reason_code is ReasonCode.PRIVACY_POLICY_BLOCKED else GatewayCode.PROVIDER_ROUTE_FORBIDDEN if decision.reason_code is ReasonCode.PROVIDER_ROUTE_FORBIDDEN else GatewayCode.OPTIMIZATION_BLOCKED
            raise GatewayError(code, 403 if code is not GatewayCode.OPTIMIZATION_BLOCKED else 422)
        if decision.selected_strategy in {Strategy.NO_OP, Strategy.RAW_FORWARD}:
            prepared = PreparedRequest(body=raw_body, original_route=original, route=original, stream=stream)
            invoke_method(self, "authorize_dispatch", prepared)
            return prepared
        destination = self.providers.route(decision.target_provider, decision.target_model)
        probe = PreparedRequest(body=raw_body, original_route=original, route=destination, stream=stream)
        invoke_method(self, "authorize_dispatch", probe)  # A forbidden destination is STOP, never raw fallback.
        result = None
        optimizer_failed = False
        try:
            executor = self.executors[decision.selected_strategy]
            context = ExecutionContext(decision=decision, features=features, pricing=pricing, capabilities=capabilities,
                policy=self.policy, destination_route_allowed=True, chunk_permissions=self.chunk_permissions,
                token_counter=self.token_counter, structure_config=self.structure_config,
                request_token_counter=self.request_token_counter,
                destination_pricing=self.providers.pricing(destination) if decision.selected_strategy is Strategy.MODEL_ROUTE else None,
                destination_capabilities=self.providers.capabilities(destination) if decision.selected_strategy is Strategy.MODEL_ROUTE else None,
                destination_supports_structured_output=self.destination_supports_structured_output, tool_protocol=self.tool_protocol)
            with stage_scope("optimizer"):
                result = invoke_method(executor, "execute", clone_payload(payload), context, kind=CallbackKind.STRATEGY)
            result.__post_init__()
            if result.success:
                result = replace(result, transformed_request=clone_payload(result.transformed_request))
                if result.transformed_request.get("model") != destination.model or result.transformed_request.get("provider", destination.provider) != destination.provider:
                    raise GatewayError(GatewayCode.PROVIDER_ROUTE_FORBIDDEN, 403)
                validate_json_numbers(result.transformed_request)
                verify_transform(payload, result.transformed_request, context, decision.selected_strategy)
        except GatewayError:
            raise
        except PluginExecutionError as error:
            optimizer_failed = True
            plugin_failure = error.metadata
        except Exception:
            optimizer_failed = True
        if optimizer_failed:
            return invoke_method(self, "_raw_fallback", features, pricing, capabilities, original, raw_body, stream, ReasonCode.OPTIMIZER_FAILED, plugin_failure)
        result = cast(StrategyExecutionResult, result)
        evaluation = None
        if result.success:
            if not validate_tool_transform(payload, result.transformed_request, self.tool_protocol):
                evaluation = tool_chain_failure()
                return invoke_method(self, "_raw_fallback", features, pricing, capabilities, original, raw_body, stream, ReasonCode.QUALITY_BELOW_FLOOR)
            # Independent dispatch checkpoint also covers overridden executors.
            measurement_failed = False
            try:
                metadata = inspect_structure(cast(dict, result.transformed_request), self.token_counter, self.structure_config)
                count = TokenCount(estimated_token_count=metadata.input_tokens,
                    tokenizer_confidence=metadata.tokenizer_confidence, exact=False)
                if self.request_token_counter is not None:
                    count = invoke_method(self.request_token_counter, "count_request", clone_payload(result.transformed_request),
                        self.providers.capabilities(destination), kind=CallbackKind.REQUEST_COUNTER)
                    if type(count) is not TokenCount:
                        raise ValueError("Typed token measurement required")
                    count.__post_init__()
                revised = revalidate_economics(payload, result.transformed_request, context, metadata, count,
                    result.execution_latency_ms, result.observation)
            except GatewayError:
                raise
            except Exception:
                measurement_failed = True
            if measurement_failed:
                return invoke_method(self, "_raw_fallback", features, pricing, capabilities, original, raw_body, stream, ReasonCode.OPTIMIZER_FAILED)
            if not revised.eligible:
                return invoke_method(self, "_raw_fallback", features, pricing, capabilities, original, raw_body, stream, ReasonCode.OPTIMIZER_FAILED)
            result = replace(result, diagnostics=replace(result.diagnostics, revised_economics=revised))
            evaluator_failed = False
            plugin_failure = None
            try:
                with stage_scope("evaluator"):
                    evaluation = invoke_method(self.evaluator, "evaluate", clone_payload(payload),
                        clone_payload(result.transformed_request), decision.selected_strategy, kind=CallbackKind.EVALUATOR)
                if type(evaluation) is not EvaluationResult:
                    raise ValueError("Typed evaluator metadata required")
                evaluation.__post_init__()
            except GatewayError:
                raise
            except PluginExecutionError as error:
                evaluator_failed = True
                plugin_failure = error.metadata
            except Exception:
                evaluator_failed = True
            if evaluator_failed:
                return invoke_method(self, "_raw_fallback", features, pricing, capabilities, original, raw_body, stream, ReasonCode.EVALUATOR_FAILED, plugin_failure)
            revised = revalidate_economics(payload, result.transformed_request, context, metadata, count,
                max(result.execution_latency_ms, (perf_counter() - optimization_start) * 1000), result.observation)
            if not revised.eligible:
                return invoke_method(self, "_raw_fallback", features, pricing, capabilities, original, raw_body, stream, ReasonCode.OPTIMIZER_FAILED)
        features = invoke_method(self, "_current_features", features, original)
        invoke_method(self, "authorize_dispatch", probe)
        gate = FallbackController().handle_execution(result, features, pricing, capabilities, self.policy,
            destination_route_allowed=True, evaluation=evaluation)
        if not gate.use_optimized:
            if gate.fallback_action is not FallbackAction.RAW_FORWARD:
                raise GatewayError(GatewayCode.OPTIMIZATION_BLOCKED, 422)
            prepared = PreparedRequest(body=raw_body, original_route=original, route=original, stream=stream, plugin_failure=result.diagnostics.plugin_failure)
        else:
            prepared = PreparedRequest(body=json.dumps(result.transformed_request, ensure_ascii=False, allow_nan=False,
                separators=(",", ":")).encode("utf-8"), original_route=original, route=destination, stream=stream)
        invoke_method(self, "authorize_dispatch", prepared)
        return prepared


from ..plugins.execution import _register_internal_type
_register_internal_type(ConservativeRequestEvaluator)
_register_internal_type(GatewayPipeline)
