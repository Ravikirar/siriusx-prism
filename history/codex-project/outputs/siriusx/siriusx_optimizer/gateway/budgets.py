"""Bounded request-local work. Threads cannot dispatch or mutate caller objects."""
from concurrent.futures import ThreadPoolExecutor
from contextvars import ContextVar
from dataclasses import dataclass
from functools import wraps
from threading import BoundedSemaphore, Event, Lock
from time import monotonic
import anyio
from ..numeric import sane_number, MAX_LATENCY_MS
from .security import GatewayCode, GatewayError
from ..plugins.context import CURRENT_PLUGIN_SCOPE, PluginScope
from contextlib import contextmanager
from ..plugins.execution import execution_scope, invoke_callback, invoke_method


@dataclass(frozen=True, slots=True, kw_only=True)
class ExecutionBudgets:
    analyzer_max_ms: float = 1000
    planner_max_ms: float = 500
    optimizer_max_ms: float = 1000
    evaluator_max_ms: float = 1000
    total_optimization_max_ms: float = 3000

    def __post_init__(self):
        for name in self.__dataclass_fields__:
            if type(getattr(self, name)) not in (int, float):
                raise ValueError("Finite numeric execution budget required")
            sane_number(getattr(self, name), minimum=0.001, maximum=MAX_LATENCY_MS)


class BudgetExceeded(Exception):
    def __init__(self):
        super().__init__("OPTIMIZATION_BUDGET_EXCEEDED")


class BudgetTracker:
    """Only immutable metadata crosses the timeout boundary, never payloads."""
    def __init__(self, budgets):
        self.budgets = budgets
        self.started = monotonic()
        self.stage = "analyzer"
        self.stage_started = self.started
        self.cancelled = Event()
        self.lock = Lock()
        self.features = None
        self.model = None
        self.stream = False

    def remaining(self):
        with self.lock:
            now = monotonic()
            return min(self.budgets.total_optimization_max_ms / 1000 - (now - self.started),
                getattr(self.budgets, self.stage + "_max_ms") / 1000 - (now - self.stage_started))

    def check(self):
        if self.cancelled.is_set() or self.remaining() <= 0:
            self.cancelled.set()
            raise BudgetExceeded()

    def enter(self, stage):
        self.check()
        with self.lock:
            self.stage, self.stage_started = stage, monotonic()


CURRENT = ContextVar("siriusx_request_budget", default=None)
# A single process-wide pool and admission bound. Abandoned jobs retain their
# slot until the function really exits: repeated timeouts cannot multiply threads
# or create an unbounded queue. No authorization headers enter this pool.
_POOL = ThreadPoolExecutor(max_workers=4, thread_name_prefix="siriusx-optimization")
_SLOTS = BoundedSemaphore(4)
_WAITERS = BoundedSemaphore(64)


@contextmanager
def stage_scope(stage):
    tracker = CURRENT.get()
    if tracker is not None:
        tracker.enter(stage)
    token = None
    if tracker is not None:
        token = CURRENT_PLUGIN_SCOPE.set(PluginScope(cancelled=tracker.cancelled, remaining_seconds=tracker.remaining))
    try:
        yield
    finally:
        if token is not None:
            CURRENT_PLUGIN_SCOPE.reset(token)
    if tracker is not None:
        tracker.check()


def run_stage(stage, callback):
    """Legacy callback entry point; unknown callbacks cannot execute locally."""
    with stage_scope(stage):
        return invoke_callback(callback)


def budgeted_prepare(function):
    @wraps(function)
    def wrapped(self, payload, raw_body, **kwargs):
        from .pipeline import GatewayPipeline
        if type(self) is not GatewayPipeline:
            raise GatewayError(GatewayCode.CONFIGURATION_UNAVAILABLE, 503)
        current = CURRENT.get()
        if current is not None:
            scope = CURRENT_PLUGIN_SCOPE.set(PluginScope(cancelled=current.cancelled, remaining_seconds=current.remaining))
            try:
                with execution_scope(self.callback_supervisor):
                    return function(self, payload, raw_body, **kwargs)
            finally:
                CURRENT_PLUGIN_SCOPE.reset(scope)
        tracker = BudgetTracker(self.budgets)
        token = CURRENT.set(tracker)
        scope = CURRENT_PLUGIN_SCOPE.set(PluginScope(cancelled=tracker.cancelled, remaining_seconds=tracker.remaining))
        try:
            with execution_scope(self.callback_supervisor):
                result = function(self, payload, raw_body, **kwargs)
            tracker.check()
            return result
        except BudgetExceeded:
            return invoke_method(self, 'timeout_fallback', tracker, raw_body)
        finally:
            CURRENT_PLUGIN_SCOPE.reset(scope)
            CURRENT.reset(token)
    return wrapped


async def offload_prepare(pipeline, raw_body, *, bypass=False):
    from .pipeline import GatewayPipeline
    if type(pipeline) is not GatewayPipeline:
        raise GatewayError(GatewayCode.CONFIGURATION_UNAVAILABLE, 503)
    from .security import parse_payload
    if not _WAITERS.acquire(blocking=False):
        raise GatewayError(GatewayCode.OPTIMIZATION_BLOCKED, 422)
    tracker = BudgetTracker(pipeline.budgets)
    try:
        while not _SLOTS.acquire(blocking=False):
            tracker.check()
            await anyio.sleep(0.005)
    except BudgetExceeded:
        raise GatewayError(GatewayCode.OPTIMIZATION_BLOCKED, 422) from None
    finally:
        _WAITERS.release()
    def work():
        token = CURRENT.set(tracker)
        try:
            payload = parse_payload(raw_body)
            tracker.check()
            return invoke_method(pipeline, 'prepare', payload, raw_body, bypass=bypass)
        finally:
            CURRENT.reset(token)
    try:
        future = _POOL.submit(work)
    except Exception:
        _SLOTS.release()
        raise GatewayError(GatewayCode.INTERNAL_ERROR, 500) from None
    future.add_done_callback(lambda _: _SLOTS.release())
    try:
        while not future.done():
            tracker.check()
            await anyio.sleep(max(0.0001, min(0.01, tracker.remaining())))
        try:
            prepared = future.result()
            tracker.check()
            return prepared
        except BudgetExceeded:
            raise
    except BudgetExceeded:
        tracker.cancelled.set()
        return invoke_method(pipeline, 'timeout_fallback', tracker, raw_body)
    finally:
        # Client cancellation/disconnect also invalidates all later worker steps.
        tracker.cancelled.set()


from ..plugins.execution import _register_internal_type
_register_internal_type(BudgetTracker)
