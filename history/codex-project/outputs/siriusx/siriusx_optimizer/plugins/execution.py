"""Authoritative dispatch: reviewed exact internal types, or supervised workers.

No caller-controlled trust flag. Unknown objects/descriptors are never resolved.
"""
import atexit
from contextlib import contextmanager
from contextvars import ContextVar
from time import monotonic
from types import FunctionType, GetSetDescriptorType
from typing import cast
from typing import Any
from .legacy_codec import unpack
from .models import PluginCode, PluginSpec, PluginType, PluginFailure, failure
from .registration import CallbackKind, CallbackRegistration, register_callback, register_method
from .supervisor import PluginSupervisor, PluginExecutionError

_DEFAULT = PluginSupervisor()
atexit.register(_DEFAULT.close)
_CURRENT: ContextVar[PluginSupervisor | None] = ContextVar("siriusx_callback_service", default=None)


@contextmanager
def execution_scope(supervisor):
    if type(supervisor) is not PluginSupervisor:
        raise ValueError("Typed supervised execution service required")
    token = _CURRENT.set(supervisor)
    try:
        yield
    finally:
        _CURRENT.reset(token)


def _reject(code, kind=PluginType.EXTENSION):
    raise PluginExecutionError(cast(PluginFailure, failure(code, kind, 0).failure))


_INTERNAL_REGISTRY: list[tuple[type, dict[str, Any]]] = []
_INTERNAL_NAMES = frozenset({
    ('siriusx_optimizer.tokenization', 'HeuristicTokenCounter'),
    ('siriusx_optimizer.tokenization', 'FunctionTokenCounter'),
    ('siriusx_optimizer.gateway.pipeline', 'GatewayPipeline'),
    ('siriusx_optimizer.gateway.pipeline', 'ConservativeRequestEvaluator'),
    ('siriusx_optimizer.gateway.security', 'SecurityPolicy'),
    ('siriusx_optimizer.gateway.budgets', 'BudgetTracker'),
    ('siriusx_optimizer.gateway.providers', 'ProviderHTTP'),
    *((f'siriusx_optimizer.strategies.{module}', name) for module, name in (
        ('noop', 'NoOpStrategy'), ('cache_align', 'CacheAlignStrategy'),
        ('deduplicate', 'DeduplicateStrategy'), ('prune', 'PruneContextStrategy'),
        ('native_compaction', 'NativeCompactionStrategy'), ('model_route', 'ModelRouteStrategy'),
        ('semantic_compression', 'SemanticCompressionStrategy'), ('semantic_compression', 'IdentityCompressor'))),
    *(('siriusx_optimizer.plugins.adapters', name) for name in (
        'IsolatedCompressor', 'IsolatedNativeAdapter', 'IsolatedEvaluator',
        'IsolatedCandidateSource', 'IsolatedRequestCounter')),
})
_SEALED_NAMES: set[tuple[str, str]] = set()


def _register_internal_type(cls):
    # Called by finite shipped modules at definition time. The snapshot prevents
    # instance/class monkeypatches from replacing reviewed dispatch functions.
    if any(cls is stored for stored, _ in _INTERNAL_REGISTRY):
        return
    from types import ModuleType
    import sys
    from abc import ABCMeta
    if type(cls) is not type and type(cls) is not ABCMeta:
        raise ValueError('Reviewed internal type required')
    key = (type.__getattribute__(cls, '__module__'), type.__getattribute__(cls, '__name__'))
    if any(type(part) is not str for part in key) or key not in _INTERNAL_NAMES or key in _SEALED_NAMES:
        raise ValueError('Reviewed internal type required')
    module = sys.modules.get(key[0])
    if type(module) is not ModuleType or vars(module).get(key[1]) is not cls:
        raise ValueError('Reviewed internal type required')
    methods: dict[str, Any] = {}
    stored_type = cast(type, cls)
    for base in stored_type.__mro__:
        for name, candidate in vars(base).items():
            if name not in methods and type(candidate) is FunctionType:
                methods[name] = candidate
            if name == '__dict__' and type(candidate) is GetSetDescriptorType and '__instance_dictionary__' not in methods:
                methods['__instance_dictionary__'] = candidate
    _INTERNAL_REGISTRY.append((stored_type, methods))
    _SEALED_NAMES.add(key)


def _internal_types():
    return tuple(cls for cls, _ in _INTERNAL_REGISTRY)


def in_supervised_worker():
    from .worker import ACTIVE_CONNECTION
    from multiprocessing import current_process
    return ACTIVE_CONNECTION is not None and current_process().name == "siriusx-plugin-worker"


def is_internal_strategy(value):
    from ..strategies import (NoOpStrategy, CacheAlignStrategy, DeduplicateStrategy, PruneContextStrategy,
        NativeCompactionStrategy, SemanticCompressionStrategy, ModelRouteStrategy)
    return any(type(value) is cls for cls in (NoOpStrategy, CacheAlignStrategy, DeduplicateStrategy,
        PruneContextStrategy, NativeCompactionStrategy, SemanticCompressionStrategy, ModelRouteStrategy))


def is_isolated_binding(value):
    from .adapters import (IsolatedCompressor, IsolatedNativeAdapter, IsolatedEvaluator,
        IsolatedCandidateSource, IsolatedRequestCounter)
    return any(type(value) is cls for cls in (IsolatedCompressor, IsolatedNativeAdapter, IsolatedEvaluator,
        IsolatedCandidateSource, IsolatedRequestCounter))


def invoke_callback(target, *args, kind=CallbackKind.GENERIC, **kwargs):
    if in_supervised_worker():
        from .legacy_worker import invoke_in_worker
        return invoke_in_worker(target, None, args, kwargs)
    # len is a shipped deterministic primitive for exact text only; not a blanket
    # grant of trust to arbitrary builtin callable objects.
    if target is len and len(args) == 1 and type(args[0]) is str and not kwargs:
        return len(args[0])
    supervisor = _CURRENT.get() or _DEFAULT
    started = monotonic()
    deadline = started + supervisor.limits.callback_prepare_timeout_ms / 1000
    registration = target if type(target) is CallbackRegistration else register_callback(
        target, kind, timeout_ms=supervisor.limits.plugin_execution_timeout_ms)
    if not registration.isolation_compatible or registration.reference is None:
        _reject(PluginCode.CALLBACK_NOT_ISOLATABLE)
    if type(registration.reference) is not PluginSpec or type(registration.callback_kind) is not CallbackKind:
        _reject(PluginCode.CALLBACK_NOT_ISOLATABLE)
    reference = cast(PluginSpec, registration.reference)
    if monotonic() >= deadline:
        _reject(PluginCode.CALLBACK_PREPARATION_TIMEOUT)
    envelope = {"module": reference.module, "function": reference.function, "args": args, "kwargs": kwargs,
        "bind_instance": registration.bind_instance, "instance_state": registration.instance_state,
        "read_only_inputs": registration.callback_kind is CallbackKind.CACHE_ORDER}
    outcome = supervisor.call(PluginSpec(module="siriusx_optimizer.plugins.legacy_worker", function="execute"),
        envelope, timeout_ms=registration.configured_timeout_ms, legacy=True)
    if not outcome.success:
        metadata = cast(PluginFailure, outcome.failure)
        if metadata.code is PluginCode.CAPACITY_EXHAUSTED:
            from dataclasses import replace
            metadata = replace(metadata, code=PluginCode.CALLBACK_CAPACITY_EXHAUSTED)
        raise PluginExecutionError(metadata)
    invalid = False
    if type(outcome.value) is dict and set(outcome.value) == {'tag', 'code'} and outcome.value['tag'] == 'gateway_stop':
        from ..gateway.security import GatewayError, GatewayCode
        code = outcome.value['code']
        if type(code) is str and code in {'PRIVACY_POLICY_BLOCKED', 'PROVIDER_ROUTE_FORBIDDEN'}:
            raise GatewayError(GatewayCode(code), 403)
    try:
        wire = outcome.value
        if type(wire) is dict and wire.get("tag") == "callback" and registration.owner_state is not None:
            counters = wire.get("counters")
            if type(counters) is not dict or any(key not in {"calls", "called"} for key in counters):
                raise ValueError("Invalid callback counters")
            for key, value in counters.items():
                if type(value) is not bool and (type(value) is not int or not 0 <= value <= 1_000_000):
                    raise ValueError("Invalid callback counter")
                registration.owner_state[key] = value
        return unpack(outcome.value)
    except Exception:
        invalid = True
    if invalid:
        _reject(PluginCode.INVALID_RESULT)


def invoke_method(target, method, *args, kind=CallbackKind.GENERIC, **kwargs):
    if type(method) is not str:
        _reject(PluginCode.CALLBACK_NOT_ISOLATABLE)
    if in_supervised_worker():
        from .legacy_worker import invoke_in_worker
        return invoke_in_worker(target, method, args, kwargs)
    for cls, methods in _INTERNAL_REGISTRY:
        if type(target) is cls:
            function = methods.get(method)
            if function is not None:
                descriptor = methods.get('__instance_dictionary__')
                if descriptor is not None and method in descriptor.__get__(target, cls):
                    _reject(PluginCode.CALLBACK_NOT_ISOLATABLE)
                for base in cls.__mro__:
                    namespace = type.__getattribute__(base, '__dict__')
                    if method in namespace:
                        if namespace[method] is not function:
                            _reject(PluginCode.CALLBACK_NOT_ISOLATABLE)
                        break
                return function(target, *args, **kwargs)
    # A legacy function can retain the old positional signature. Unknown bound
    # objects are rejected without executing __getattribute__/property hooks.
    if method == "__call__" and (type(target) is FunctionType or type(target) is str or type(target) is CallbackRegistration):
        return invoke_callback(target, *args, kind=kind, **kwargs)
    if type(target) is CallbackRegistration or type(target) is FunctionType or type(target) is str:
        return invoke_callback(target, *args, kind=kind, **kwargs)
    supervisor = _CURRENT.get() or _DEFAULT
    registration = register_method(target, method, kind, timeout_ms=supervisor.limits.plugin_execution_timeout_ms)
    return invoke_callback(registration, *args, kind=kind, **kwargs)


def raise_if_routing_stop(error):
    """Approved fixed denial signals remain terminal across every extension layer."""
    from ..gateway.security import GatewayError, GatewayCode
    if type(error) is GatewayError and error.code in {GatewayCode.PRIVACY_POLICY_BLOCKED, GatewayCode.PROVIDER_ROUTE_FORBIDDEN}:
        raise GatewayError(error.code, 403) from None
