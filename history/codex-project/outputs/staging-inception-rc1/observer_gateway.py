# ruff: noqa: BLE001 -- Fixed startup error only; never log payload exceptions.
"""Temporary external I/O observer around the unchanged frozen RC1 application.

No shipped methods, callback approvals, timeout or policy values are patched.
HTTPX event hooks observe network I/O; ASGI send records a handoff, not a packet.
The observer exposes only closed metadata on its loopback-only diagnostic port.
"""
import asyncio
import json
import logging
from contextvars import ContextVar

import httpx
from stream_trace import Probe, outbound_metadata

ACTIVE = ContextVar("synthetic_probe", default=None)
ORIGINAL_CLIENT = httpx.AsyncClient


class ObservedStream(httpx.AsyncByteStream):
    def __init__(self, stream, probe):
        self.stream, self.probe = stream, probe

    async def __aiter__(self):
        try:
            async for chunk in self.stream:
                self.probe.frame.feed(chunk)
                yield chunk  # Same bytes, same order, no reassembly or rewriting.
        except httpx.TimeoutException:
            self.probe.fail("TIMEOUT")
            raise
        except asyncio.CancelledError:
            self.probe.fail("CLIENT_DISCONNECT")
            raise
        except Exception:
            self.probe.fail("GATEWAY_STREAM_ERROR")
            raise
        finally:
            self.probe.frame.finish()

    async def aclose(self):
        try:
            await self.stream.aclose()
        finally:
            self.probe.mark("upstream_stream_closed")


async def request_hook(request):
    probe = ACTIVE.get()
    if probe is None:
        return
    probe.outbound = outbound_metadata(request)
    probe.mark("provider_request_started")
    request.extensions["trace"] = probe.transport_trace


async def response_hook(response):
    probe = ACTIVE.get()
    if probe is None:
        return
    probe.http_status = response.status_code
    probe.mark("provider_headers_received")
    if response.is_stream_consumed:
        probe.frame.feed(response.content)
        probe.frame.finish()
    else:
        response.stream = ObservedStream(response.stream, probe)


def observed_client(*args, **kwargs):
    # Leave all constructor settings (including timeout=30) exactly as supplied.
    hooks = {name: list(values) for name, values in kwargs.get("event_hooks", {}).items()}
    hooks.setdefault("request", []).append(request_hook)
    hooks.setdefault("response", []).append(response_hook)
    kwargs["event_hooks"] = hooks
    return ORIGINAL_CLIENT(*args, **kwargs)


class ObserverApp:
    def __init__(self, application):
        self.application, self.latest, self.active = application, None, False

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.application(scope, receive, send)
        if scope["path"] == "/__staging_trace":
            data = {"active": self.active, "probe": self.latest}
            body = json.dumps(data, allow_nan=False).encode()
            await send({"type": "http.response.start", "status": 200, "headers": [
                (b"content-type", b"application/json"), (b"cache-control", b"no-store")]})
            await send({"type": "http.response.body", "body": body})
            return
        if scope["path"] != "/v1/chat/completions":
            return await self.application(scope, receive, send)
        probe = Probe("SIRIUSX_SERVER")
        token = ACTIVE.set(probe)
        self.active, self.latest = True, None

        async def observed_receive():
            message = await receive()
            if message["type"] == "http.request" and not message.get("more_body", False):
                probe.mark("request_body_received")
            elif message["type"] == "http.disconnect" and probe.timestamps["stream_completed"] is None:
                probe.fail("CLIENT_DISCONNECT")
            return message

        async def observed_send(message):
            await send(message)
            if message["type"] == "http.response.body":
                if message.get("body"):
                    probe.mark("first_client_byte_forwarded")
                if not message.get("more_body", False):
                    probe.mark("final_client_event")
                    probe.mark("stream_completed")

        try:
            await self.application(scope, observed_receive, observed_send)
        except BaseException:
            if probe.error == "NONE":
                probe.fail("GATEWAY_STREAM_ERROR")
            raise
        finally:
            probe.frame.finish()
            self.latest = probe.metadata()
            self.active = False
            ACTIVE.reset(token)


def main():
    logging.disable(logging.CRITICAL)
    import uvicorn
    from siriusx_optimizer.runtime import create_runtime_app
    from siriusx_optimizer.runtime_config import RuntimeConfig
    config = RuntimeConfig.from_env()
    httpx.AsyncClient = observed_client
    application = ObserverApp(create_runtime_app(config))
    uvicorn.run(application, host=config.bind_host, port=config.bind_port, workers=1,
                access_log=False, log_config=None, timeout_graceful_shutdown=config.shutdown_seconds)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        raise SystemExit(78) from None
