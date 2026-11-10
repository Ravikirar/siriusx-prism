"""Spawn-only, one-shot supervised processes; bounded admission and recovery."""
from dataclasses import dataclass, field
from _thread import LockType
from multiprocessing.process import BaseProcess
from typing import Any, cast, Protocol
import multiprocessing
from threading import Condition, Event, Lock, Thread
from time import monotonic
from .context import CURRENT_PLUGIN_SCOPE
from .models import PluginCode, PluginLimits, PluginOutcome, PluginSpec, PluginFailure, failure
from .process_guard import ProcessGuard
from .worker import worker_main
from .codec import encode, decode
from .legacy_codec import PreparationTimeout
from ..numeric import sane_number


class PluginExecutionError(Exception):
    def __init__(self, metadata: PluginFailure):
        self.metadata = metadata
        super().__init__(metadata.code.value)


class PipeEndpoint(Protocol):
    def close(self) -> None: ...
    def recv_bytes(self, maxlength: int | None = None) -> bytes: ...
    def send_bytes(self, buffer: bytes) -> None: ...
    def poll(self, timeout: float = 0.0) -> bool: ...


@dataclass
class _Job:
    process: BaseProcess
    connection: PipeEndpoint = field(repr=False)
    lock: LockType = field(default_factory=Lock, repr=False)
    done: Event = field(default_factory=Event)
    guard: ProcessGuard | None = None
    cleaned: bool = False
    cleanup_failed: bool = False
    stop_code: PluginCode | None = None
    pid: int | None = None


@dataclass
class _IdleWorker:
    """A started one-shot worker which has received no request data."""
    process: BaseProcess
    connection: PipeEndpoint = field(repr=False)
    guard: ProcessGuard
    pid: int


class PluginSupervisor:
    """The catalog is trusted configuration, never user-selected module paths.

    Every admitted invocation leases a fresh one-shot process. Empty ready
    workers may wait in a bounded startup pool, but no worker handles more than
    one invocation. A bounded watchdog can kill it while parent IPC is blocked.
    No pickle payloads, raw content files, or unlimited pending jobs.
    """
    def __init__(self, limits: PluginLimits = PluginLimits()) -> None:
        if type(limits) is not PluginLimits:
            raise ValueError("Typed plugin limits required")
        limits.__post_init__()
        self.limits = limits
        self._context = multiprocessing.get_context("spawn")
        self._condition = Condition()
        self._closed = Event()
        self._inflight = self._queued = self._spawned = self._reaped = self._terminated = self._started = self._callbacks_started = 0
        self._jobs: dict[int, _Job] = {}
        self._idle: list[_IdleWorker] = []
        self._warming = 0
        self._warm_target = 0
        self._warm_threads: list[Thread] = []

    def stats(self):
        with self._condition:
            return {"inflight": self._inflight, "queued": self._queued, "spawned": self._spawned,
                "reaped": self._reaped, "terminated": self._terminated, "started": self._started,
                "callbacks_started": self._callbacks_started,
                "closed": self._closed.is_set(), "live_worker_pids": tuple(job.pid for job in self._jobs.values() if job.pid is not None),
                "idle_worker_pids": tuple(worker.pid for worker in self._idle), "warming": self._warming}

    def _begin_warmup(self, warm_workers: int) -> None:
        if type(warm_workers) is not int or not 1 <= warm_workers <= 8:
            raise ValueError("Warm worker count must be between one and eight")
        if self._closed.is_set():
            raise RuntimeError("Plugin supervisor is closed")
        to_start: list[Thread] = []
        with self._condition:
            self._warm_target = max(self._warm_target, warm_workers)
            manager_count = min(4, self._warm_target)
            while len(self._warm_threads) < manager_count:
                thread = Thread(target=self._maintain_warm_pool,
                    name=f"siriusx-plugin-warmup-{len(self._warm_threads)}", daemon=True)
                self._warm_threads.append(thread)
                to_start.append(thread)
            for thread in to_start:
                thread.start()
            self._condition.notify_all()

    def startup(self, *, warm_workers: int = 4, timeout_seconds: float = 15.0) -> None:
        """Start empty one-shot workers before serving requests.

        Worker launch and READY handshakes happen here or in the fixed bounded
        replenisher threads, outside request stages. Workers receive no callback,
        request body, credentials, or other request state until leased.
        """
        if type(timeout_seconds) not in (int, float) or timeout_seconds <= 0:
            raise ValueError("Positive startup timeout required")
        sane_number(timeout_seconds, minimum=0.001, maximum=60)
        self._begin_warmup(warm_workers)
        with self._condition:
            deadline = monotonic() + timeout_seconds
            while len(self._idle) < self._warm_target:
                if self._closed.is_set():
                    raise RuntimeError("Plugin supervisor closed during startup")
                if monotonic() >= deadline:
                    raise RuntimeError("Plugin worker startup timed out")
                self._condition.wait(min(0.02, deadline - monotonic()))

    def _new_idle_worker(self) -> _IdleWorker:
        parent, child = self._context.Pipe(duplex=True)
        process = self._context.Process(target=worker_main, args=(child,),
            name="siriusx-plugin-worker", daemon=True)
        try:
            process.start()
            pid = process.pid
            if pid is None:
                raise RuntimeError("Worker failed to start")
            guard = ProcessGuard(pid)
            with self._condition:
                self._spawned += 1
            child.close()
            deadline = monotonic() + 10.0
            while monotonic() < deadline and not self._closed.is_set():
                if parent.poll(0.02):
                    if parent.recv_bytes(32) == b"READY":
                        return _IdleWorker(process, parent, guard, pid)
                    break
                if not process.is_alive():
                    break
            raise RuntimeError("Worker did not become ready")
        except BaseException:
            child.close()
            parent.close()
            if process.pid is not None:
                try:
                    if process.is_alive():
                        process.terminate()
                    if 'guard' in locals():
                        guard.close()
                    process.join(0.5)
                    if process.is_alive():
                        process.kill(); process.join(0.5)
                    if not process.is_alive():
                        process.close()
                        with self._condition:
                            self._reaped += 1
                except Exception:
                    self._closed.set()
            raise

    def _maintain_warm_pool(self) -> None:
        while not self._closed.is_set():
            with self._condition:
                while (not self._closed.is_set() and
                        len(self._idle) + self._warming >= self._warm_target):
                    self._condition.wait(0.05)
                if self._closed.is_set():
                    return
                self._warming += 1
            worker = None
            try:
                worker = self._new_idle_worker()
            except Exception:
                # Startup failures remain closed to callback dispatch. Back off
                # to keep a failed OS process launch from spinning a CPU core.
                with self._condition:
                    self._warming -= 1
                    self._condition.notify_all()
                self._closed.wait(0.05)
                continue
            with self._condition:
                self._warming -= 1
                if self._closed.is_set():
                    close_now = True
                else:
                    self._idle.append(worker)
                    close_now = False
                    self._condition.notify_all()
            if close_now:
                self._stop_idle(worker)

    def _stop_idle(self, worker: _IdleWorker) -> None:
        try:
            if worker.process.pid is not None:
                if worker.process.is_alive():
                    worker.process.terminate()
                worker.guard.close()
                worker.process.join(0.1)
                if worker.process.is_alive():
                    worker.process.kill(); worker.process.join(0.5)
                if not worker.process.is_alive():
                    worker.process.close()
                    with self._condition:
                        self._reaped += 1
        except Exception:
            self._closed.set()
        finally:
            worker.connection.close()

    def _lease_idle(self, deadline: float, cancelled: Event | None) -> _IdleWorker | None:
        if self._warm_target == 0:
            return None
        with self._condition:
            while not self._idle:
                if self._closed.is_set() or (cancelled is not None and cancelled.is_set()):
                    return None
                remaining = deadline - monotonic()
                if remaining <= 0:
                    return None
                self._condition.wait(min(0.01, remaining))
            worker = self._idle.pop(0)
            self._condition.notify_all()
        if worker.process.is_alive():
            return worker
        self._stop_idle(worker)
        return self._lease_idle(deadline, cancelled)

    def _stop(self, job: _Job, code: PluginCode | None) -> None:
        with job.lock:
            if job.cleaned:
                return
            if code is not None and job.stop_code is None:
                job.stop_code = code
            process = job.process
            forced = False
            try:
                if process.pid is not None:
                    if process.is_alive() and code is not None:
                        forced = True
                        process.terminate()
                    if job.guard is not None:
                        job.guard.close()
                    process.join(0.1)
                    if process.is_alive():
                        forced = True
                        process.kill()
                        process.join(0.5)
                    if process.is_alive():
                        job.cleanup_failed = True
                        self._closed.set()
                        return
                    with self._condition:
                        self._reaped += 1
                        self._terminated += int(forced)
                    process.close()
            except Exception:
                job.cleanup_failed = True
                self._closed.set()
                return
            finally:
                job.connection.close()
            job.cleaned = True
            job.done.set()

    def _watch(self, job: _Job, deadline: float, cancelled: Event | None) -> None:
        while not job.done.is_set():
            code = (PluginCode.SHUTDOWN if self._closed.is_set() else
                PluginCode.CANCELLED if cancelled is not None and cancelled.is_set() else
                PluginCode.EXECUTION_TIMEOUT if monotonic() >= deadline else None)
            if code is not None:
                self._stop(job, code)
                return
            job.done.wait(min(0.01, max(0.0001, deadline - monotonic())))

    def call(self, spec: PluginSpec, value: Any, *, cancelled: Event | None = None, timeout_ms: float | None = None,
             legacy: bool = False) -> PluginOutcome:
        if type(spec) is not PluginSpec:
            raise ValueError("Trusted plugin specification required")
        spec.__post_init__()
        start = monotonic()
        if type(legacy) is not bool or legacy and (spec.module, spec.function) != ("siriusx_optimizer.plugins.legacy_worker", "execute"):
            return failure(PluginCode.CALLBACK_NOT_ISOLATABLE, spec.plugin_type, 0)
        if cancelled is not None and type(cancelled) is not Event:
            return failure(PluginCode.CALLBACK_NOT_ISOLATABLE, spec.plugin_type, 0)
        scope = CURRENT_PLUGIN_SCOPE.get()
        budget = self.limits.plugin_execution_timeout_ms
        if timeout_ms is not None:
            from ..numeric import sane_number
            sane_number(timeout_ms, minimum=0.001, maximum=60000)
            budget = min(budget, timeout_ms)
        if scope is not None:
            from .context import remaining_budget
            invalid_scope = False
            try:
                seconds = remaining_budget(scope)
            except Exception:
                invalid_scope = True
            if invalid_scope:
                return failure(PluginCode.CALLBACK_NOT_ISOLATABLE, spec.plugin_type, 0)
            budget = min(budget, max(0, seconds * 1000))
            cancelled = scope.cancelled
        deadline = start + budget / 1000
        def failed(code):
            return failure(code, spec.plugin_type, (monotonic() - start) * 1000)
        if self._closed.is_set():
            return failed(PluginCode.SHUTDOWN)
        if cancelled is not None and cancelled.is_set():
            return failed(PluginCode.CANCELLED)
        with self._condition:
            queued = False
            if self._inflight >= self.limits.plugin_max_concurrency:
                if self._queued >= self.limits.plugin_max_queue_depth:
                    return failed(PluginCode.CAPACITY_EXHAUSTED)
                self._queued += 1; queued = True
            try:
                while self._inflight >= self.limits.plugin_max_concurrency:
                    if self._closed.is_set(): return failed(PluginCode.SHUTDOWN)
                    if cancelled is not None and cancelled.is_set(): return failed(PluginCode.CANCELLED)
                    if monotonic() >= deadline: return failed(PluginCode.CAPACITY_EXHAUSTED)
                    self._condition.wait(min(0.01, max(0.0001, deadline - monotonic())))
                if self._closed.is_set(): return failed(PluginCode.SHUTDOWN)
                self._inflight += 1
            finally:
                if queued: self._queued -= 1
        job = None
        watcher = None
        try:
            try:
                prepare_deadline = min(deadline, monotonic() + self.limits.callback_prepare_timeout_ms / 1000)
                if legacy:
                    from .legacy_codec import pack
                    if type(value) is not dict or set(value) not in ({"module", "function", "args", "kwargs", "bind_instance", "instance_state"},
                            {"module", "function", "args", "kwargs", "bind_instance", "instance_state", "read_only_inputs"}):
                        return failed(PluginCode.CALLBACK_NOT_ISOLATABLE)
                    if type(value.get('read_only_inputs', False)) is not bool:
                        return failed(PluginCode.CALLBACK_NOT_ISOLATABLE)
                    value = {"module": value["module"], "function": value["function"], "bind_instance": value["bind_instance"],
                        "read_only_inputs": value.get('read_only_inputs', False),
                        "instance_state": pack(value["instance_state"], prepare_deadline),
                        "args": pack(value["args"], prepare_deadline), "kwargs": pack(value["kwargs"], prepare_deadline)}
                encoded = encode({"module":spec.module, "function":spec.function, "value":value,
                    "max_result_bytes":self.limits.max_ipc_bytes}, deadline=prepare_deadline,
                    max_bytes=self.limits.max_ipc_bytes)
                if len(encoded) > self.limits.max_ipc_bytes:
                    return failed(PluginCode.SERIALIZATION_FAILED)
            except PreparationTimeout:
                return failed(PluginCode.CALLBACK_PREPARATION_TIMEOUT)
            except Exception:
                return failed(PluginCode.CALLBACK_NOT_ISOLATABLE if legacy else PluginCode.SERIALIZATION_FAILED)
            if monotonic() >= deadline:
                return failed(PluginCode.EXECUTION_TIMEOUT)
            try:
                # Lazy users receive the same out-of-band process startup as an
                # application lifespan. The request thread never calls
                # multiprocessing.Process.start().
                self._begin_warmup(2)
            except RuntimeError:
                return failed(PluginCode.SHUTDOWN)
            idle = self._lease_idle(deadline, cancelled)
            if idle is None:
                if self._closed.is_set():
                    return failed(PluginCode.SHUTDOWN)
                if cancelled is not None and cancelled.is_set():
                    return failed(PluginCode.CANCELLED)
                return failed(PluginCode.EXECUTION_TIMEOUT if monotonic() >= deadline else PluginCode.CAPACITY_EXHAUSTED)
            job = _Job(process=idle.process, connection=idle.connection,
                guard=idle.guard, pid=idle.pid)
            with self._condition:
                if self._closed.is_set():
                    if idle is not None:
                        self._stop_idle(idle)
                    return failed(PluginCode.SHUTDOWN)
                self._jobs[id(job)] = job
            watcher = Thread(target=self._watch, args=(job,deadline,cancelled), name="siriusx-plugin-deadline", daemon=True)
            watcher.start()
            job.connection.send_bytes(encoded)
            if job.connection.recv_bytes(32) != b'STARTED':
                return failed(PluginCode.WORKER_FAILED)
            with self._condition: self._started += 1
            if legacy:
                if job.connection.recv_bytes(32) != b'CALLBACK_STARTED':
                    return failed(PluginCode.WORKER_FAILED)
                with self._condition: self._callbacks_started += 1
            result = decode(job.connection.recv_bytes(self.limits.max_ipc_bytes))
            if type(result) is not dict or type(result.get("ok")) is not bool:
                return failed(PluginCode.INVALID_RESULT)
            if not result["ok"]:
                raw_code = result.get("code")
                if type(raw_code) is not str:
                    return failed(PluginCode.INVALID_RESULT)
                code = PluginCode(raw_code)
                if code not in {PluginCode.WORKER_FAILED, PluginCode.INVALID_RESULT}:
                    return failed(PluginCode.INVALID_RESULT)
                return failed(code)
            if set(result) != {"ok", "value"}:
                return failed(PluginCode.INVALID_RESULT)
            if monotonic() >= deadline or job.stop_code is not None:
                return failed(job.stop_code or PluginCode.EXECUTION_TIMEOUT)
            return PluginOutcome(success=True, value=result["value"])
        except Exception:
            return failed(job.stop_code if job is not None and job.stop_code is not None else PluginCode.WORKER_FAILED)
        finally:
            if job is not None:
                self._stop(job, None)
                job.done.set()
                if watcher is not None: watcher.join(1)
                with self._condition:
                    if job.cleaned: self._jobs.pop(id(job), None)
            with self._condition:
                if job is None or not job.cleanup_failed:
                    self._inflight -= 1
                self._condition.notify_all()
            if job is not None and job.cleanup_failed:
                return failed(PluginCode.CLEANUP_FAILED)

    def invoke(self, spec: PluginSpec, value: Any) -> Any:
        outcome = self.call(spec, value)
        if not outcome.success:
            raise PluginExecutionError(cast(PluginFailure, outcome.failure))
        return outcome.value

    def close(self) -> None:
        self._closed.set()
        with self._condition:
            jobs = tuple(self._jobs.values())
            idle = tuple(self._idle)
            self._idle.clear()
            self._condition.notify_all()
        for job in jobs:
            self._stop(job, PluginCode.SHUTDOWN)
        for worker in idle:
            self._stop_idle(worker)
        for thread in self._warm_threads:
            thread.join(2)
        # Callers unwind and release admissions after their pipe is closed.
        deadline = monotonic() + 2
        with self._condition:
            while self._inflight and monotonic() < deadline:
                self._condition.wait(0.01)

    def __enter__(self):
        self.startup(warm_workers=2)
        return self
    def __exit__(self, *args): self.close()
