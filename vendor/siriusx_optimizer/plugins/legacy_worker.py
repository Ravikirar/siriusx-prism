"""The only direct legacy extension invocation. Always inside a supervised worker."""
import importlib
from types import FunctionType
from .models import PluginSpec
from .legacy_codec import pack, unpack


def execute(value):
    from . import worker
    if worker.ACTIVE_CONNECTION is None:
        raise ValueError("Supervised worker required")
    spec = PluginSpec(module=value["module"], function=value["function"])
    function = importlib.import_module(spec.module)
    parts = spec.function.split(".")
    instance = None
    if value.get("bind_instance") is True:
        cls = getattr(function, parts[0])
        function = instance = object.__new__(cls)
        state = unpack(value["instance_state"])
        if type(state) is not dict:
            raise ValueError("Invalid callback state")
        for key, item in state.items():
            object.__setattr__(instance, key, item)
        parts = parts[1:]
    for part in parts:
        function = getattr(function, part)
    from types import MethodType
    checked = function.__func__ if type(function) is MethodType else function
    if type(checked) is not FunctionType or checked.__closure__ and checked.__code__.co_freevars != ("__class__",) or "<" in checked.__qualname__:
        raise ValueError("Invalid callback reference")
    args = unpack(value["args"])
    kwargs = unpack(value["kwargs"])
    before = pack((args, kwargs)) if value.get('read_only_inputs') else None
    worker.ACTIVE_CONNECTION.send_bytes(b'CALLBACK_STARTED')
    try:
        result = function(*args, **kwargs)
    except Exception as error:
        from ..gateway.security import GatewayError, GatewayCode
        if type(error) is GatewayError and error.code in {GatewayCode.PRIVACY_POLICY_BLOCKED, GatewayCode.PROVIDER_ROUTE_FORBIDDEN}:
            return {'tag': 'gateway_stop', 'code': error.code.value}
        raise
    if before is not None and before != pack((args, kwargs)):
        return object()
    counters = {}
    if instance is not None:
        counters = {key: item for key, item in vars(instance).items() if key in {"calls", "called"}
            and (type(item) is bool or type(item) is int and 0 <= item <= 1_000_000)}
    try:
        encoded = pack(result)
    except Exception:
        # Let the authoritative worker result validator produce INVALID_RESULT.
        # No extension exception object or text crosses the pipe.
        return object()
    return {"tag": "callback", "value": encoded, "counters": counters}


def invoke_in_worker(target, method, args, kwargs):
    from .worker import ACTIVE_CONNECTION
    if ACTIVE_CONNECTION is None:
        raise ValueError("Supervised worker required")
    # Nested extension operations share the enclosing supervised process and
    # deadline. There is no thread/local fallback in the parent.
    function = target if method is None else getattr(target, method)
    return function(*args, **kwargs)
