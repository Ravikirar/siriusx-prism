"""Central defensive ceilings, not provider billing limits or prices."""
import math
from decimal import Decimal

MAX_TOKENS = 1_000_000_000
MAX_MONEY = 1_000_000_000_000
MAX_LATENCY_MS = 86_400_000
MAX_JSON_NUMBER = 1_000_000_000_000_000


class NumericBoundsError(ValueError):
    pass


def sane_number(value, *, maximum=MAX_JSON_NUMBER, minimum=-MAX_JSON_NUMBER):
    if type(value) not in (int, float, Decimal):
        raise NumericBoundsError("Invalid numeric metadata")
    finite = value.is_finite() if type(value) is Decimal else (math.isfinite(value) if type(value) is float else True)
    if not finite or value < minimum or value > maximum:
        raise NumericBoundsError("Numeric metadata outside defensive bounds")
    if type(value) is Decimal and value and value.adjusted() < -100:
        raise NumericBoundsError("Numeric metadata outside defensive bounds")
    if type(value) is float and value and abs(value) < 1e-100:
        raise NumericBoundsError("Numeric metadata outside defensive bounds")
    return value


def validate_json_numbers(value, *, maximum=MAX_JSON_NUMBER):
    """Includes unknown compatible extension fields; bounded single traversal."""
    pending = [(value, 0)]
    while pending:
        item, depth = pending.pop()
        if depth > 64:
            raise ValueError("Unsupported request structure")
        if type(item) in (int, float):
            sane_number(item, maximum=maximum, minimum=-maximum)
        elif type(item) is dict:
            pending.extend((child, depth + 1) for child in item.values())
        elif type(item) is list:
            pending.extend((child, depth + 1) for child in item)
