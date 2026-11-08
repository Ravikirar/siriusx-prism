"""RC service launcher: one ASGI process, bounded plugin pool, packaged dashboard."""
import json
from importlib.resources import files
from starlette.responses import FileResponse, JSONResponse, Response
from .runtime_config import RuntimeConfig, ConfigurationError
from .operational_logging import configure_logging
from .plugins import PluginSupervisor
from .gateway.app import create_app
from .gateway.pipeline import GatewayPipeline
from .telemetry import NullTelemetrySink, JSONLineMetadataSink
from .telemetry_schema import TelemetryLabels

_ASSETS = frozenset({"index.html", "styles.css", "app.mjs", "metrics.mjs", "fixtures.mjs", "version.json"})
_HEADERS = {"cache-control": "no-store", "x-content-type-options": "nosniff", "referrer-policy": "no-referrer",
    "content-security-policy": "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'"}


def create_runtime_app(config: RuntimeConfig | None = None):
    config = config if config is not None else RuntimeConfig.from_env()
    providers, security, policy, limits = config.services()
    supervisor = PluginSupervisor(limits)
    pipeline = GatewayPipeline(providers, security, policy, callback_supervisor=supervisor,
        budgets=config.budgets, plugin_warm_workers=config.worker_warm_pool)
    application = create_app(pipeline)
    if config.telemetry_enabled:
        if config.telemetry_destination is None:
            supervisor.close()
            raise ConfigurationError()
        application.state.telemetry_sink = JSONLineMetadataSink(config.telemetry_destination,
            labels=TelemetryLabels(allowed_routes=config.allowed_routes))
    else:
        application.state.telemetry_sink = NullTelemetrySink()
    assets = files("siriusx_optimizer").joinpath("static/dashboard")
    if config.dashboard_enabled:
        if not assets.joinpath("index.html").is_file():
            supervisor.close()
            raise ConfigurationError()

        @application.get("/api/metadata")
        async def metadata():
            data = json.loads(assets.joinpath("metadata.json").read_text(encoding="utf-8"))
            return JSONResponse(data, headers=_HEADERS)

        @application.get("/")
        @application.get("/dashboard/")
        @application.get("/dashboard/{asset}")
        async def dashboard(asset="index.html"):
            if asset not in _ASSETS:
                return Response(status_code=404, headers=_HEADERS)
            return FileResponse(str(assets.joinpath(asset)), headers=_HEADERS)
    return application


def main():
    configure_logging()
    try:
        config = RuntimeConfig.from_env()
        application = create_runtime_app(config)
    except Exception:
        # No chained configuration exception, filename, environment, or repr.
        import logging
        logging.error("CONFIGURATION_INVALID")
        raise SystemExit(78) from None
    configure_logging(config.log_level)
    import uvicorn
    uvicorn.run(application, host=config.bind_host, port=config.bind_port, workers=1,
        access_log=False, log_config=None, timeout_graceful_shutdown=config.shutdown_seconds)


if __name__ == "__main__":
    main()
