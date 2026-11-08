"""Small HTTPS helper: fixed hosts, no redirects, bounded bodies, no retries,
and errors reduced to fixed codes. Provider error bodies are never shown,
logged or stored; only a status class is kept."""
import json
import logging

import httpx

from .errors import Code, PrismError

MAX_RESPONSE_BYTES = 2 * 1024 * 1024
ALLOWED_HOSTS = frozenset({"generativelanguage.googleapis.com", "api.inceptionlabs.ai",
                           "siriusxai.com"})

for _name in ("httpx", "httpcore"):
    logging.getLogger(_name).setLevel(logging.CRITICAL + 1)


def client(transport=None) -> httpx.Client:
    return httpx.Client(transport=transport, follow_redirects=False,
                        timeout=httpx.Timeout(120.0, connect=10.0),
                        limits=httpx.Limits(max_connections=4, max_keepalive_connections=2),
                        headers={"user-agent": "SiriusX-Prism"})


def _status_error(status: int) -> PrismError:
    if status in (401, 403):
        return PrismError(Code.KEY_REJECTED, status=status)
    if status == 429:
        return PrismError(Code.PROVIDER_BUSY, status=status)
    if status == 413:
        return PrismError(Code.TOO_LARGE, status=status)
    if status == 400 or status == 404 or status == 422:
        return PrismError(Code.INVALID_REQUEST, status=status)
    return PrismError(Code.PROVIDER_ERROR, status=status)


def _looks_like_bad_key(raw: bytes) -> bool:
    """Gemini reports bad keys as HTTP 400 with a fixed reason code."""
    try:
        value = json.loads(raw[:65536])
        error = value.get("error", {}) if type(value) is dict else {}
        details = error.get("details", []) if type(error) is dict else []
        reasons = {d.get("reason") for d in details if type(d) is dict}
        return "API_KEY_INVALID" in reasons or error.get("status") == "UNAUTHENTICATED"
    except Exception:  # noqa: BLE001
        return False


def post_json(session: httpx.Client, url: str, payload: dict, headers: dict, *, cancelled=None,
              timeout: float | None = None) -> tuple[dict, int]:
    """POST JSON and return (parsed body, status). Raises PrismError only."""
    host = httpx.URL(url).host
    if host not in ALLOWED_HOSTS:
        raise PrismError(Code.INTERNAL)
    if cancelled is not None and cancelled.is_set():
        raise PrismError(Code.CANCELLED)
    body = json.dumps(payload, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode()
    try:
        with session.stream("POST", url, content=body,
                            headers={"content-type": "application/json", **headers},
                            timeout=timeout or session.timeout) as response:
            data = bytearray()
            for chunk in response.iter_bytes():
                data.extend(chunk)
                if len(data) > MAX_RESPONSE_BYTES:
                    raise PrismError(Code.RESPONSE_INVALID, status=response.status_code)
                if cancelled is not None and cancelled.is_set():
                    raise PrismError(Code.CANCELLED)
            status = response.status_code
    except PrismError:
        raise
    except httpx.TimeoutException:
        raise PrismError(Code.TIMEOUT) from None
    except (httpx.ConnectError, httpx.NetworkError):
        raise PrismError(Code.NETWORK) from None
    except httpx.HTTPError:
        raise PrismError(Code.PROVIDER_ERROR) from None
    if status != 200:
        if status == 400 and _looks_like_bad_key(bytes(data)):
            raise PrismError(Code.KEY_REJECTED, status=status)
        raise _status_error(status)
    try:
        value = json.loads(bytes(data))
    except ValueError:
        raise PrismError(Code.RESPONSE_INVALID, status=status) from None
    if type(value) is not dict:
        raise PrismError(Code.RESPONSE_INVALID, status=status)
    return value, status


def get_json(session: httpx.Client, url: str, headers: dict | None = None, timeout: float = 10.0):
    host = httpx.URL(url).host
    if host not in ALLOWED_HOSTS:
        raise PrismError(Code.INTERNAL)
    try:
        response = session.get(url, headers=headers or {}, timeout=timeout, follow_redirects=False)
    except httpx.TimeoutException:
        raise PrismError(Code.TIMEOUT) from None
    except httpx.HTTPError:
        raise PrismError(Code.NETWORK) from None
    if response.status_code != 200 or len(response.content) > MAX_RESPONSE_BYTES:
        raise _status_error(response.status_code)
    try:
        return response.json()
    except ValueError:
        raise PrismError(Code.RESPONSE_INVALID) from None
