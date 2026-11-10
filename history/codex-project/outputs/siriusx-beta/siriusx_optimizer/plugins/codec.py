"""Plain JSON only, with no user-defined serialization hooks."""
import json
from time import monotonic
from ..numeric import validate_json_numbers


def validate_ipc_value(value, *, deadline=None, max_bytes=64 * 1024 * 1024):
    pending = [value]
    nodes = 0
    size = 0
    while pending:
        if deadline is not None and monotonic() >= deadline:
            from .legacy_codec import PreparationTimeout
            raise PreparationTimeout()
        item = pending.pop(); nodes += 1
        if nodes > 1_000_000:
            raise ValueError("IPC structure exceeds limit")
        if type(item) is dict:
            if len(item) > 1_000_000:
                raise ValueError("IPC structure exceeds limit")
            if any(type(key) is not str for key in item):
                raise ValueError("Plain JSON keys required")
            size += sum(len(key) for key in item)
            pending.extend(item.values())
        elif type(item) is list:
            if len(item) > 1_000_000:
                raise ValueError("IPC structure exceeds limit")
            pending.extend(item)
        elif type(item) is str:
            size += len(item)
        elif type(item) is int and item.bit_length() > 128:
            raise ValueError("IPC number exceeds limit")
        elif item is not None and not any(type(item) is cls for cls in (str, int, float, bool)):
            raise ValueError("Plain JSON values required")
        if size > max_bytes:
            raise ValueError("IPC size exceeds limit")
    validate_json_numbers(value)


def encode(value, *, deadline=None, max_bytes=64 * 1024 * 1024):
    validate_ipc_value(value, deadline=deadline, max_bytes=max_bytes)
    result = json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")
    if deadline is not None and monotonic() >= deadline:
        from .legacy_codec import PreparationTimeout
        raise PreparationTimeout()
    return result


def decode(value):
    def pairs(items):
        result = {}
        for key, item in items:
            if key in result: raise ValueError("Duplicate IPC field")
            result[key] = item
        return result
    result = json.loads(value.decode("utf-8"), object_pairs_hook=pairs)
    validate_ipc_value(result)
    return result
