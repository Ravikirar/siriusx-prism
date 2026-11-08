"""Explicit cooperative native-async contract. Synchronous hooks are rejected."""
from threading import BoundedSemaphore
from types import FunctionType
from uuid import uuid4
import anyio
import httpx
from ..plugins.registration import ExecutionClass


class ApprovedAsyncTransport(httpx.AsyncBaseTransport):
    """Approved coroutine handler must never perform blocking synchronous work.

    Cancellation is cooperative; this contract grants no trust to sync handlers.
    The owner explicitly approves nonblocking behavior at registration.
    """
    execution_class = ExecutionClass.ASYNC_EXTERNAL

    def __init__(self, handler, *, timeout_ms=1000, max_concurrency=2, max_queue_depth=8):
        from ..numeric import sane_number
        if type(handler) is not FunctionType or not handler.__code__.co_flags & 0x80:
            raise ValueError("Approved native coroutine required")
        if type(max_concurrency) is not int or type(max_queue_depth) is not int:
            raise ValueError("Integer async limits required")
        sane_number(timeout_ms, minimum=0.001, maximum=60000)
        sane_number(max_concurrency, minimum=1, maximum=32)
        sane_number(max_queue_depth, minimum=0, maximum=256)
        self._handler = handler
        self.timeout_ms = timeout_ms
        self._slots = BoundedSemaphore(max_concurrency)
        self._admission = BoundedSemaphore(max_concurrency + max_queue_depth)
        self.callback_id = uuid4()

    async def handle_async_request(self, request):
        if not self._admission.acquire(blocking=False):
            raise httpx.PoolTimeout("CALLBACK_CAPACITY_EXHAUSTED")
        acquired = False
        try:
            with anyio.fail_after(self.timeout_ms / 1000):
                while not self._slots.acquire(blocking=False):
                    await anyio.sleep(0.005)
                acquired = True
                # Only a registration-validated native coroutine may be awaited.
                if type(self._handler) is not FunctionType or not self._handler.__code__.co_flags & 0x80:
                    raise ValueError("Approved native coroutine required")
                response = await self._handler(request)
                if type(response) is not httpx.Response:
                    raise ValueError("Typed async response required")
                return response
        finally:
            if acquired:
                self._slots.release()
            self._admission.release()
