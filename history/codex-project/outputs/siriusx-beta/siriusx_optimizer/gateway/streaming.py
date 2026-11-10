"""Opaque byte relay: network chunks never stand in for SSE event boundaries."""
import httpx
import anyio
from starlette.responses import StreamingResponse
from starlette.requests import ClientDisconnect
from .providers import UpstreamExchange
from .security import GatewayCode, GatewayError


class StreamingFailure(Exception):
    """Fixed message only; an already-started HTTP response cannot change status."""


async def upstream_bytes(exchange):
    # Pre-buffered mock transports are valid httpx responses too. Real upstream
    # exchanges use aiter_raw and preserve compression and every byte boundary.
    if exchange.response.is_stream_consumed:
        yield exchange.response.content
    else:
        async for chunk in exchange.response.aiter_raw():
            yield chunk


async def relay_bytes(exchange: UpstreamExchange):
    failure = False
    try:
        async for chunk in upstream_bytes(exchange):
            yield chunk  # No decoding, line splitting, JSON parsing, or SSE rewriting.
            await anyio.lowlevel.checkpoint()
    except Exception:
        failure = True
    finally:
        await exchange.aclose()
    if failure:
        del exchange
        raise StreamingFailure("Upstream stream interrupted")


class GatewayStreamingResponse(StreamingResponse):
    def __init__(self, exchange: UpstreamExchange, *, headers):
        super().__init__(relay_bytes(exchange), status_code=exchange.response.status_code, headers=headers)
        self._exchange = exchange

    async def __call__(self, scope, receive, send):
        failed = False
        try:
            # Watch receive on every ASGI version, including while waiting for
            # the next upstream chunk. Send errors alone detect disconnect late.
            async with anyio.create_task_group() as group:
                async def stream():
                    nonlocal failed
                    try:
                        await self.stream_response(send)
                    except (ClientDisconnect, OSError):
                        pass
                    except Exception:
                        failed = True
                    finally:
                        group.cancel_scope.cancel()
                async def watch():
                    try:
                        await self.listen_for_disconnect(receive)
                    except Exception:
                        pass
                    finally:
                        group.cancel_scope.cancel()
                group.start_soon(stream)
                await watch()
        finally:
            # Also covers disconnect before iteration, send failure, and task cancellation.
            await self._exchange.aclose()
            await self.body_iterator.aclose()
        if failed:
            raise StreamingFailure("Upstream stream interrupted")


async def until_disconnected(request, operation):
    """Cancel header waits and nonstream buffering when the caller disconnects.

    Call only after consuming the incoming body. Exceptions are fixed metadata;
    an upstream failure is never permission to resend a request.
    """
    from types import CoroutineType
    # Accept shipped coroutine operations, never synchronous coroutine factories.
    if type(operation) is not CoroutineType or not any(operation.cr_code is function.__code__
            for function in _APPROVED_OPERATIONS):
        if type(operation) is CoroutineType:
            operation.close()
        raise GatewayError(GatewayCode.CONFIGURATION_UNAVAILABLE, 503)
    result = None
    failure = None
    disconnected = False
    async with anyio.create_task_group() as group:
        async def run():
            nonlocal result, failure
            try:
                result = await operation
            except GatewayError as error:
                failure = (error.code, error.status_code)
            except Exception:
                failure = (GatewayCode.INTERNAL_ERROR, 500)
            finally:
                group.cancel_scope.cancel()
        async def watch():
            nonlocal disconnected
            try:
                while True:
                    if (await request.receive())["type"] == "http.disconnect":
                        break
            except Exception:
                pass
            disconnected = True
            group.cancel_scope.cancel()
        group.start_soon(run)
        await watch()
    if disconnected:
        operation.close()
        if type(result) is UpstreamExchange:
            await result.aclose()
        raise GatewayError(GatewayCode.CLIENT_DISCONNECTED, 499)
    if failure is not None:
        del request, operation, result
        raise GatewayError(*failure)
    if result is None:
        raise GatewayError(GatewayCode.UPSTREAM_FAILED, 502)
    return result


async def read_response(exchange: UpstreamExchange, *, max_bytes: int) -> bytes:
    chunks = bytearray()
    failure = None
    try:
        async for chunk in upstream_bytes(exchange):
            if len(chunks) + len(chunk) > max_bytes:
                failure = GatewayCode.UPSTREAM_FAILED
                break
            chunks.extend(chunk)
    except httpx.TimeoutException:
        failure = GatewayCode.UPSTREAM_TIMEOUT
    except Exception:
        failure = GatewayCode.UPSTREAM_FAILED
    finally:
        await exchange.aclose()
    if failure is not None:
        del exchange, chunks
        raise GatewayError(failure, 504 if failure is GatewayCode.UPSTREAM_TIMEOUT else 502)
    return bytes(chunks)


from .providers import ProviderHTTP
from .budgets import offload_prepare
_APPROVED_OPERATIONS = (ProviderHTTP.open, offload_prepare, read_response)
