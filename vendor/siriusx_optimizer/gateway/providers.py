"""Explicit route catalog and request-scoped httpx exchanges. No API-key config."""
from dataclasses import dataclass, field, fields
import math
from urllib.parse import urlsplit
import anyio
import httpx
from types import FunctionType
from ..contracts import ProviderPricing
from ..provider_registry import ProviderRegistry
from .security import GatewayCode, GatewayError, disable_transport_logging
from .async_transport import ApprovedAsyncTransport


@dataclass(frozen=True, slots=True, kw_only=True)
class ProviderRoute:
    provider: str
    model: str
    endpoint: str
    allow_local_http: bool = False

    def __post_init__(self):
        failed = False
        try:
            url = urlsplit(self.endpoint)
            failed = (type(self.provider) is not str or type(self.model) is not str or not self.provider or not self.model or
                type(self.allow_local_http) is not bool or not url.hostname or url.username is not None or url.password is not None or
                bool(url.query) or bool(url.fragment) or url.scheme not in {"http", "https"} or
                url.scheme == "http" and not (self.allow_local_http and url.hostname in {"localhost", "127.0.0.1", "::1"}))
            _ = url.port
        except Exception:
            failed = True
        if failed:
            raise ValueError("Trusted fixed provider endpoint required")


class GatewayProviders:
    def __init__(self, registry: ProviderRegistry, routes: tuple[ProviderRoute, ...] = ()):
        if type(registry) is not ProviderRegistry or type(routes) is not tuple or any(type(r) is not ProviderRoute for r in routes):
            raise ValueError("Configured provider metadata required")
        self.registry = registry
        self._routes: dict[tuple[str, str], ProviderRoute] = {}
        self._models: dict[str, ProviderRoute] = {}
        for route in routes:
            route.__post_init__()
            registry.get(route.provider, route.model)
            if route.model in self._models or (route.provider, route.model) in self._routes:
                raise ValueError("Unique configured model routes required")
            self._routes[route.provider, route.model] = route
            self._models[route.model] = route

    def original_route(self, model):
        route = self._models.get(model)
        if route is None:
            raise GatewayError(GatewayCode.PROVIDER_ROUTE_FORBIDDEN, 403)
        return route

    def route(self, provider, model):
        route = self._routes.get((provider, model))
        if route is None:
            raise GatewayError(GatewayCode.PROVIDER_ROUTE_FORBIDDEN, 403)
        return route

    def capabilities(self, route):
        return self.registry.get(route.provider, route.model).capabilities

    def pricing(self, route):
        schedule = self.registry.get(route.provider, route.model).pricing
        values = {item.name: getattr(schedule, item.name) for item in fields(schedule)}
        for key in values:
            if "cost_per_million" in key and values[key] is not None:
                values[key] = float(values[key])
        return ProviderPricing(**values)


@dataclass(slots=True)
class UpstreamExchange:
    response: httpx.Response = field(repr=False)
    client: httpx.AsyncClient = field(repr=False)
    closed: bool = False

    async def aclose(self):
        if self.closed:
            return
        self.closed = True
        self.response.request.headers.pop("authorization", None)
        self.client.cookies.clear()
        with anyio.CancelScope(shield=True):
            try:
                await self.response.aclose()
            except Exception:
                pass
            try:
                await self.client.aclose()
            except Exception:
                pass


class ProviderHTTP:
    transport: httpx.AsyncBaseTransport | None
    from ..plugins.models import ExecutionKind
    execution_kind = ExecutionKind.NATIVE_ASYNC
    def __init__(self, *, timeout_seconds: float = 30, transport: httpx.AsyncBaseTransport | None = None):
        if type(timeout_seconds) not in (int, float) or not math.isfinite(timeout_seconds) or timeout_seconds <= 0:
            raise ValueError("Positive provider timeout required")
        self.timeout_seconds = timeout_seconds
        # A native coroutine supplied through the supported mock transport
        # contract is adapted to the same bounded approved async interface.
        # Synchronous handlers remain rejected and are never evaluated here.
        handler = vars(transport).get("handler") if type(transport) is httpx.MockTransport else None
        if type(handler) is FunctionType and handler.__code__.co_flags & 0x80:
            self.transport = ApprovedAsyncTransport(handler, timeout_ms=min(timeout_seconds * 1000, 60000))
        else:
            self.transport = transport

    async def open(self, route: ProviderRoute, body: bytes, authorization: str, *, stream: bool) -> UpstreamExchange:
        disable_transport_logging()
        # httpx.MockTransport's async facade may directly invoke a synchronous
        # handler. Arbitrary transports cannot inherit implicit async approval.
        if self.transport is not None and type(self.transport) is not httpx.AsyncHTTPTransport and type(self.transport) is not ApprovedAsyncTransport:
            raise GatewayError(GatewayCode.UPSTREAM_FAILED, 502)
        client = httpx.AsyncClient(transport=self.transport, timeout=self.timeout_seconds, trust_env=False, follow_redirects=False)
        outbound = client.build_request("POST", route.endpoint, content=body, headers={
            "authorization": authorization, "content-type": "application/json", "accept-encoding": "identity",
            "accept": "text/event-stream" if stream else "application/json"})
        failure = None
        response = None
        try:
            response = await client.send(outbound, stream=True, follow_redirects=False)
            if response.status_code < 200 or response.status_code >= 300:
                failure = GatewayCode.UPSTREAM_FAILED
            else:
                return UpstreamExchange(response=response, client=client)
        except (httpx.TimeoutException, TimeoutError):
            failure = GatewayCode.UPSTREAM_TIMEOUT
        except Exception:
            failure = GatewayCode.UPSTREAM_FAILED
        finally:
            if response is None or failure is not None:
                outbound.headers.pop("authorization", None)
                client.cookies.clear()
                with anyio.CancelScope(shield=True):
                    if response is not None:
                        try:
                            await response.aclose()
                        except Exception:
                            pass
                    try:
                        await client.aclose()
                    except Exception:
                        pass
        del authorization, body, outbound, response, client
        raise GatewayError(failure, 504 if failure is GatewayCode.UPSTREAM_TIMEOUT else 502)


def downstream_headers(response: httpx.Response) -> dict[str, str]:
    mime = response.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    headers = {"content-type": mime if mime in {"application/json", "text/event-stream"} else "application/octet-stream",
        "cache-control": "no-store", "x-content-type-options": "nosniff"}
    encoding = response.headers.get("content-encoding", "").lower()
    if encoding in {"gzip", "br", "deflate", "zstd"} and not response.is_stream_consumed:
        headers["content-encoding"] = encoding
    return headers


from ..plugins.execution import _register_internal_type
_register_internal_type(ProviderHTTP)
