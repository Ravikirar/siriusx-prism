"""FastAPI chat-completions gateway. Defaults are unconfigured and fail closed."""
from fastapi import FastAPI, Request
from contextlib import asynccontextmanager
import anyio
from starlette.responses import JSONResponse, Response
from ..config import default_policy
from ..provider_registry import ProviderRegistry
from .pipeline import GatewayPipeline
from .providers import GatewayProviders, ProviderHTTP, downstream_headers
from .security import GatewayCode, GatewayError, SecurityPolicy, disable_transport_logging, request_headers
from .streaming import GatewayStreamingResponse, read_response, until_disconnected
from .budgets import offload_prepare
from ..plugins.execution import invoke_method
from ..release import release_identity


def error_response(code: GatewayCode, status_code: int):
    return JSONResponse({"error": {"code": code.value, "message": "Gateway request could not be completed"}},
        status_code=status_code, headers={"cache-control": "no-store"})


def create_app(pipeline: GatewayPipeline | None = None, *, provider_http: ProviderHTTP | None = None,
        max_request_bytes: int = 8 * 1024 * 1024, max_response_bytes: int = 16 * 1024 * 1024) -> FastAPI:
    if type(max_request_bytes) is not int or max_request_bytes <= 0 or type(max_response_bytes) is not int or max_response_bytes <= 0:
        raise ValueError("Positive gateway size limits required")
    pipeline = pipeline if pipeline is not None else GatewayPipeline(GatewayProviders(ProviderRegistry()), SecurityPolicy(), default_policy())
    provider_http = provider_http if provider_http is not None else ProviderHTTP()
    if type(pipeline) is not GatewayPipeline or type(provider_http) is not ProviderHTTP:
        raise ValueError("Shipped gateway orchestration and provider required")
    disable_transport_logging()
    @asynccontextmanager
    async def lifespan(application):
        try:
            await anyio.to_thread.run_sync(invoke_method, pipeline, "startup_plugins")
            application.state.initialized = True
            yield
        finally:
            application.state.initialized = False
            await anyio.to_thread.run_sync(invoke_method, pipeline, "shutdown_plugins")
    application = FastAPI(debug=False, docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    application.state.initialized = False

    @application.get("/health/live")
    async def live():
        return JSONResponse({"status": "live"}, headers={"cache-control": "no-store"})

    @application.get("/health/ready")
    async def ready():
        operational = False
        try:
            operational = application.state.initialized and bool(pipeline.providers.registry.keys())
            for supervisor in invoke_method(pipeline, "plugin_supervisors"):
                stats = supervisor.stats()
                operational = operational and not stats["closed"] and bool(stats["idle_worker_pids"] or stats["live_worker_pids"])
        except Exception:
            operational = False
        return JSONResponse({"status": "ready" if operational else "not_ready"},
            status_code=200 if operational else 503, headers={"cache-control": "no-store"})

    @application.get("/version")
    async def version():
        return JSONResponse(release_identity(), headers={"cache-control": "no-store"})

    @application.post("/v1/chat/completions")
    async def chat_completions(request: Request):
        exchange = None
        failure = None
        authorization = None
        try:
            invoke_method(pipeline, "preflight")  # Before credentials or content.
            authorization, bypass = request_headers(request.scope["headers"])
            content_type = request.headers.get("content-type", "application/json").split(";", 1)[0].strip().lower()
            if content_type != "application/json" and not content_type.endswith("+json"):
                raise GatewayError(GatewayCode.INVALID_REQUEST, 400)
            length = request.headers.get("content-length")
            if length is not None and (not length.isascii() or not length.isdigit()):
                raise GatewayError(GatewayCode.INVALID_REQUEST, 400)
            if length is not None and int(length) > max_request_bytes:
                raise GatewayError(GatewayCode.REQUEST_TOO_LARGE, 413)
            body = bytearray()
            async for chunk in request.stream():
                if len(body) + len(chunk) > max_request_bytes:
                    raise GatewayError(GatewayCode.REQUEST_TOO_LARGE, 413)
                body.extend(chunk)
            raw_body = bytes(body)
            del body
            prepared = await until_disconnected(request, offload_prepare(pipeline, raw_body, bypass=bypass))
            invoke_method(pipeline, "authorize_dispatch", prepared)
            exchange = await until_disconnected(request, invoke_method(provider_http, "open",
                prepared.route, prepared.body, authorization, stream=prepared.stream))
            headers = downstream_headers(exchange.response)
            if prepared.stream:
                return GatewayStreamingResponse(exchange, headers=headers)
            content = await until_disconnected(request, read_response(exchange, max_bytes=max_response_bytes))
            return Response(content=content, status_code=exchange.response.status_code, headers=headers)
        except GatewayError as error:
            failure = (error.code, error.status_code)
        except Exception:
            # App-level failures never trigger forwarding. Only the pipeline's
            # explicit optimizer/evaluator stages may request policy-gated raw.
            failure = (GatewayCode.INTERNAL_ERROR, 500)
        finally:
            authorization = None
        if exchange is not None:
            await exchange.aclose()
        return error_response(*failure)

    return application


app = create_app()
