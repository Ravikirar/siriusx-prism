"""Content-blind diagnostics for one manually authorized provider observation."""
import socket
import ssl
import re
from time import perf_counter

import httpx

STAGES = frozenset({'DNS', 'TCP_CONNECT', 'TLS', 'REQUEST_WRITE',
    'RESPONSE_HEADERS', 'RESPONSE_BODY', 'TIMEOUT', 'CLIENT_PROTOCOL', 'UNKNOWN'})


def _chain(error):
    seen = set()
    for _ in range(8):
        if error is None or id(error) in seen:
            break
        seen.add(id(error))
        yield error
        error = error.__cause__ or error.__context__


def classify(error, phase):
    chain = tuple(_chain(error))
    if any(isinstance(item, socket.gaierror) for item in chain):
        return 'DNS'
    if any(isinstance(item, ssl.SSLError) for item in chain):
        return 'TLS'
    if isinstance(error, (httpx.TimeoutException, TimeoutError)):
        return 'TIMEOUT'
    if isinstance(error, httpx.ConnectError):
        return 'TCP_CONNECT'
    if isinstance(error, httpx.WriteError):
        return 'REQUEST_WRITE'
    if isinstance(error, (httpx.RemoteProtocolError, httpx.LocalProtocolError)):
        return 'CLIENT_PROTOCOL'
    if isinstance(error, httpx.ReadError):
        return 'RESPONSE_BODY' if phase == 'RESPONSE_BODY' else 'RESPONSE_HEADERS'
    return phase if phase in STAGES else 'UNKNOWN'


def record(error, *, phase, started, http_status=None, provider_request_id=None):
    """Never copy exception text: it may include keys, URLs, or request data.

    The message is a conservative, normalized description of the exception.
    The actual exception class and exposed numeric socket code remain useful.
    """
    stage = classify(error, phase)
    code = None
    for item in _chain(error):
        candidate = getattr(item, 'winerror', None)
        if type(candidate) is not int:
            candidate = getattr(item, 'errno', None)
        if type(candidate) is int:
            code = candidate
            break
    messages = {
        'DNS': 'DNS resolution failed',
        'TCP_CONNECT': 'TCP connection failed',
        'TLS': 'TLS negotiation failed',
        'REQUEST_WRITE': 'Request write failed',
        'RESPONSE_HEADERS': 'Response headers unavailable',
        'RESPONSE_BODY': 'Response body read failed',
        'TIMEOUT': 'Provider observation timed out',
        'CLIENT_PROTOCOL': 'HTTP client protocol error',
        'UNKNOWN': 'Unclassified transport error',
    }
    if type(http_status) is int and http_status != 200:
        classification = 'PROVIDER_UNAVAILABLE' if http_status == 429 or 500 <= http_status <= 599 else 'PROVIDER_HTTP_ERROR'
        exception_type, message, stage = 'HTTPStatus', f'HTTP {http_status}', 'RESPONSE_HEADERS'
    else:
        classification = 'TRANSPORT_FAILURE'
        exception_type = f'{type(error).__module__}.{type(error).__name__}'
        if not re.fullmatch(r'[A-Za-z0-9_.]{1,100}', exception_type):
            exception_type = 'UnknownException'
        message = messages[stage]
    return dict(failure_classification=classification, failure_stage=stage,
        exception_type=exception_type, exception_message=message,
        elapsed_ms=(perf_counter()-started)*1000, os_socket_error_code=code,
        http_status=http_status if type(http_status) is int else None,
        provider_request_id=provider_request_id)
