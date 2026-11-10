"""No import, descriptors, callable objects, or user serialization at registration."""
from dataclasses import dataclass, field
from enum import StrEnum
import sys
from types import FunctionType, MethodType, ModuleType, GetSetDescriptorType
from uuid import UUID, uuid4
from typing import cast
from .models import PluginSpec, PluginType


class ExecutionClass(StrEnum):
    TRUSTED_INTERNAL = "TRUSTED_INTERNAL"
    ASYNC_EXTERNAL = "ASYNC_EXTERNAL"
    SYNC_EXTERNAL = "SYNC_EXTERNAL"


class CallbackKind(StrEnum):
    GENERIC = "GENERIC"
    CANDIDATE = "CANDIDATE"
    COMPRESSOR = "COMPRESSOR"
    EVALUATOR = "EVALUATOR"
    SEMANTIC_EVALUATOR = "SEMANTIC_EVALUATOR"
    TEXT_COUNTER = "TEXT_COUNTER"
    REQUEST_COUNTER = "REQUEST_COUNTER"
    NATIVE_COMPACTOR = "NATIVE_COMPACTOR"
    CACHE_ORDER = "CACHE_ORDER"
    CAPABILITY = "CAPABILITY"
    SECURITY = "SECURITY"
    STRATEGY = "STRATEGY"


@dataclass(frozen=True, slots=True)
class CallbackRegistration:
    callback_id: UUID
    callback_kind: CallbackKind
    execution_class: ExecutionClass
    isolation_compatible: bool
    configured_timeout_ms: float
    reference: PluginSpec | None = field(repr=False)
    bind_instance: bool = field(default=False, repr=False)
    instance_state: dict | None = field(default=None, repr=False, compare=False)
    owner_state: dict | None = field(default=None, repr=False, compare=False)

    def __post_init__(self):
        from ..numeric import sane_number
        if (type(self.callback_id) is not UUID or type(self.callback_kind) is not CallbackKind
                or self.execution_class is not ExecutionClass.SYNC_EXTERNAL
                or type(self.isolation_compatible) is not bool or type(self.bind_instance) is not bool
                or self.reference is not None and type(self.reference) is not PluginSpec
                or self.instance_state is not None and type(self.instance_state) is not dict
                or self.owner_state is not None and type(self.owner_state) is not dict
                or type(self.configured_timeout_ms) not in (int, float)):
            raise ValueError('Typed callback registration required')
        sane_number(self.configured_timeout_ms, minimum=0.001, maximum=60000)

    def metadata(self):
        return {"callback_id": str(self.callback_id), "callback_kind": self.callback_kind.value,
            "execution_class": self.execution_class.value, "isolation_compatible": self.isolation_compatible,
            "configured_timeout_ms": self.configured_timeout_ms}


def register_callback(value, kind=CallbackKind.GENERIC, *, timeout_ms=750):
    from ..numeric import sane_number
    if type(kind) is not CallbackKind:
        raise ValueError("Typed callback kind required")
    sane_number(timeout_ms, minimum=0.001, maximum=60000)
    if type(value) is MethodType and type(value.__func__) is FunctionType:
        return register_method(value.__self__, value.__func__.__name__, kind, timeout_ms=timeout_ms)
    reference = None
    # Access only exact built-in function metadata: no __getattr__/__repr__,
    # descriptors, imports, or plugin property evaluation in the parent.
    if type(value) is FunctionType:
        module_name, name = value.__module__, value.__qualname__
        module = sys.modules.get(module_name) if type(module_name) is str and len(module_name) <= 128 else None
        if (type(module_name) is str and module_name != "__main__" and type(name) is str
                and "." not in name and "<" not in name and type(module) is ModuleType
                and vars(module).get(name) is value and not cast(FunctionType, value).__closure__
                and not cast(FunctionType, value).__code__.co_flags & (0x80 | 0x200)):  # coroutine / async generator
            try:
                reference = PluginSpec(module=module_name, function=name, plugin_type=PluginType.EXTENSION)
            except ValueError:
                pass
    elif type(value) is str and len(value) <= 257 and value.count(":") == 1:
        reference_module, function = value.split(":")
        try:
            reference = PluginSpec(module=reference_module, function=function)
        except ValueError:
            pass
    return CallbackRegistration(uuid4(), kind, ExecutionClass.SYNC_EXTERNAL,
        reference is not None, float(timeout_ms), reference)


def register_method(value, method, kind=CallbackKind.GENERIC, *, timeout_ms=750):
    """Support importable Python instances with closed derived metadata state.

    Constructors and method resolution run inside the killable worker. Instance
    Plain ephemeral JSON and closed metadata may cross IPC. Arbitrary objects,
    descriptors and custom serializers are never evaluated in the parent.
    """
    registration = register_callback(None, kind, timeout_ms=timeout_ms)
    if type(method) is not str or len(method) > 128:
        return registration
    cls = type(value)
    from abc import ABCMeta
    if type(cls) is not type and type(cls) is not ABCMeta:
        return registration
    # Bypass user metaclass attribute overrides during bounded metadata reads.
    module_name = type.__getattribute__(cls, "__module__")
    name = type.__getattribute__(cls, "__qualname__")
    if type(module_name) is not str or module_name == "__main__" or type(name) is not str or len(name) > 128 or "." in name or "<" in name:
        return registration
    module = sys.modules.get(module_name) if len(module_name) <= 128 else None
    if type(module) is not ModuleType or vars(module).get(name) is not cls:
        return registration
    function = None
    for base in type.__getattribute__(cls, '__mro__'):
        namespace = type.__getattribute__(base, '__dict__')
        if method in namespace:
            function = namespace[method]
            break
    if type(function) is not FunctionType or function.__code__.co_flags & (0x80 | 0x200):
        return registration
    descriptor = None
    for base in type.__getattribute__(cls, "__mro__"):
        namespace = type.__getattribute__(base, "__dict__")
        if "__dict__" in namespace:
            descriptor = namespace["__dict__"]
            break
    if type(descriptor) is not GetSetDescriptorType:
        return registration
    state = descriptor.__get__(value, cls)
    if type(state) is not dict or len(state) > 64:
        return registration
    from .legacy_codec import _types, _enum_types
    from ..contracts import Contract
    import re
    metadata_types = tuple(cls for cls in _types().values() if issubclass(cls, Contract)) + tuple(_enum_types().values())
    snapshot = {}
    for key, item in state.items():
        if type(key) is not str or not re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]{0,127}", key):
            return registration
        if not (item is None or any(type(item) is allowed for allowed in (str, int, float, bool, list, tuple, dict, frozenset) + metadata_types)):
            return registration
        # Recursive validation belongs to admitted, deadline-bounded preparation.
        snapshot[key] = item
    try:
        reference = PluginSpec(module=module_name, function=name + "." + method)
    except ValueError:
        return registration
    from dataclasses import replace
    return replace(registration, reference=reference, isolation_compatible=True, bind_instance=True,
        instance_state=snapshot, owner_state=state)
