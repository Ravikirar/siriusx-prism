"""Fixed errors and deny-by-default metadata policy; no credentials are stored."""
from dataclasses import dataclass
from enum import StrEnum
import json
import logging
import re
from decimal import Decimal
from typing import Protocol
from ..plugins.execution import invoke_method
from ..plugins.registration import CallbackKind
from ..enums import PrivacyStatus
from ..numeric import validate_json_numbers, sane_number


class GatewayCode(StrEnum):
    INVALID_REQUEST = "INVALID_REQUEST"
    AUTHORIZATION_REQUIRED = "AUTHORIZATION_REQUIRED"
    REQUEST_TOO_LARGE = "REQUEST_TOO_LARGE"
    PRIVACY_POLICY_BLOCKED = "PRIVACY_POLICY_BLOCKED"
    PROVIDER_ROUTE_FORBIDDEN = "PROVIDER_ROUTE_FORBIDDEN"
    CONFIGURATION_UNAVAILABLE = "CONFIGURATION_UNAVAILABLE"
    OPTIMIZATION_BLOCKED = "OPTIMIZATION_BLOCKED"
    UPSTREAM_TIMEOUT = "UPSTREAM_TIMEOUT"
    UPSTREAM_FAILED = "UPSTREAM_FAILED"
    INTERNAL_ERROR = "INTERNAL_ERROR"
    CLIENT_DISCONNECTED = "CLIENT_DISCONNECTED"


class GatewayError(Exception):
    def __init__(self, code: GatewayCode, status_code: int):
        if type(code) is not GatewayCode or type(status_code) is not int:
            raise ValueError("Fixed gateway error required")
        self.code = code
        self.status_code = status_code
        super().__init__(code.value)


@dataclass(frozen=True, slots=True, kw_only=True)
class SecurityDecision:
    privacy_status: PrivacyStatus
    route_allowed: bool

    def __post_init__(self):
        if type(self.privacy_status) is not PrivacyStatus or type(self.route_allowed) is not bool:
            raise ValueError("Typed security metadata required")


class SecurityGuard(Protocol):
    """Trusted policy service interface; accepts only provider/model metadata."""
    def preflight(self) -> SecurityDecision: ...
    def authorize(self, provider: str, model: str) -> SecurityDecision: ...
    def permits_credential_route(self, original_provider: str, destination_provider: str) -> bool: ...


@dataclass(frozen=True, slots=True, kw_only=True)
class SecurityPolicy:
    privacy_status: PrivacyStatus = PrivacyStatus.UNKNOWN
    allowed_routes: frozenset[tuple[str, str]] = frozenset()
    # Cross-provider credential forwarding requires separate explicit permission.
    credential_routes: frozenset[tuple[str, str]] = frozenset()

    def __post_init__(self):
        if type(self.privacy_status) is not PrivacyStatus:
            raise ValueError("Typed privacy policy required")
        for routes in (self.allowed_routes, self.credential_routes):
            if type(routes) is not frozenset or any(type(route) is not tuple or len(route) != 2 or
                    any(type(label) is not str or not re.fullmatch(r"[A-Za-z0-9_.:/-]{1,128}", label) for label in route) for route in routes):
                raise ValueError("Trusted route identifiers required")

    def preflight(self):
        return SecurityDecision(privacy_status=self.privacy_status, route_allowed=True)

    def authorize(self, provider, model):
        return SecurityDecision(privacy_status=self.privacy_status, route_allowed=(provider, model) in self.allowed_routes)

    def permits_credential_route(self, original_provider, destination_provider):
        return original_provider == destination_provider or (original_provider, destination_provider) in self.credential_routes


def enforce_security(decision: SecurityDecision):
    if type(decision) is not SecurityDecision:
        raise GatewayError(GatewayCode.PRIVACY_POLICY_BLOCKED, 403)
    if decision.privacy_status is not PrivacyStatus.ALLOWED:
        raise GatewayError(GatewayCode.PRIVACY_POLICY_BLOCKED, 403)
    if not decision.route_allowed:
        raise GatewayError(GatewayCode.PROVIDER_ROUTE_FORBIDDEN, 403)


def checked_security(guard: SecurityGuard, provider=None, model=None):
    failed = False
    try:
        decision = invoke_method(guard, "preflight", kind=CallbackKind.SECURITY) if provider is None else invoke_method(guard, "authorize", provider, model, kind=CallbackKind.SECURITY)
    except Exception:
        failed = True
    if failed:
        raise GatewayError(GatewayCode.PRIVACY_POLICY_BLOCKED, 403)
    enforce_security(decision)
    return decision


def request_headers(raw_headers: list[tuple[bytes, bytes]]) -> tuple[str, bool]:
    """Return ephemeral authorization and bypass; never attach them to config."""
    auth = [value for name, value in raw_headers if name.lower() == b"authorization"]
    bypass = [value for name, value in raw_headers if name.lower() == b"x-siriusx-bypass"]
    if not auth:
        raise GatewayError(GatewayCode.AUTHORIZATION_REQUIRED, 401)
    valid = len(auth) == 1 and len(auth[0]) <= 8192 and re.fullmatch(rb"(?i:Bearer) [\x21-\x7e]+", auth[0]) is not None
    if not valid or len(bypass) > 1 or bypass and bypass[0].strip().lower() not in {b"true", b"false"}:
        del raw_headers, auth, bypass
        raise GatewayError(GatewayCode.INVALID_REQUEST, 400)
    return auth[0].decode("ascii"), bool(bypass and bypass[0].strip().lower() == b"true")


def parse_payload(body: bytes) -> dict:
    def pairs(values):
        result = {}
        for key, value in values:
            if key in result:
                raise ValueError("Duplicate request field")
            result[key] = value
        return result
    def constant(value):
        raise ValueError("Nonfinite request value")
    def floating(value):
        sane_number(Decimal(value))
        return float(value)
    failed = False
    try:
        payload = json.loads(body.decode("utf-8"), object_pairs_hook=pairs, parse_constant=constant, parse_float=floating)
        validate_json_numbers(payload)
        if type(payload) is not dict or type(payload.get("model")) is not str or not payload["model"] or type(payload.get("messages")) is not list or type(payload.get("stream", False)) is not bool:
            failed = True
    except Exception:
        failed = True
    if failed:
        del body
        raise GatewayError(GatewayCode.INVALID_REQUEST, 400)
    return payload


def disable_transport_logging():
    """httpcore debug logging includes response headers; suppress that namespace.

    Hosts must also disable body-capture middleware and access logging. This does
    not make arbitrary caller-supplied plugins safe to log customer data.
    """
    names = {"httpx", "httpcore", "httpcore.connection", "httpcore.http11", "httpcore.http2", "httpcore.proxy", "httpcore.socks"}
    names.update(name for name in logging.Logger.manager.loggerDict if name.startswith(("httpx.", "httpcore.")))
    for name in names:
        logging.getLogger(name).disabled = True


from ..plugins.execution import _register_internal_type
_register_internal_type(SecurityPolicy)
