"""Closed Inception owner mapping; no content is retained by this module."""
import json

from siriusx_beta2.errors import BetaError, Code
from siriusx_beta3.adapter import MAX_OWNER_BODY_BYTES
from siriusx_beta3.adapter import validate as validate_owner

MODEL = "mercury-2.5"
PROVIDER = "INCEPTION"
ENDPOINT = "https://api.inceptionlabs.ai/v1/chat/completions"


def validate(value):
    # Reuse the qualified normal-owner shape and bounds. The Gemini-specific
    # model check is replaced only in this separately versioned route.
    try:
        if type(value) is not dict or value.get("model") != MODEL:
            raise ValueError
        validate_owner({**value, "model": "gemini-3.8-flash"})
        if value.get("retrieved_documents") or value.get("tools") or value.get("stream", False):
            # These need a separately proven provider mapping. Never drop them.
            raise ValueError
        if value.get("response_format") is not None:
            # Provider-side schema conformance is not qualified for this route.
            raise ValueError
        return value
    except Exception:  # noqa: BLE001 - fixed error never includes content
        raise BetaError(Code.INVALID_REQUEST, 400) from None


def outbound(value):
    """NO_OP preserves every accepted provider-compatible field and message."""
    validate(value)
    result = {key: item for key, item in value.items()
              if key not in {"store", "retrieved_documents"} and item is not None}
    # Closed JSON round trip prevents a caller from mutating provider-bound data
    # after validation; store=False is local-only and not a retention guarantee.
    return json.loads(json.dumps(result, ensure_ascii=False, allow_nan=False))


__all__ = ["ENDPOINT", "MAX_OWNER_BODY_BYTES", "MODEL", "PROVIDER", "outbound", "validate"]
