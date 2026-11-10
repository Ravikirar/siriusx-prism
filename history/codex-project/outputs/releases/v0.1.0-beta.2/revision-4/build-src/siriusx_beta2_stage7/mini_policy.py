"""Qualified Stage 7 definitions; staging-only runners omitted."""
from time import monotonic

from siriusx_optimizer.plugins import PluginSpec, PluginSupervisor
from siriusx_optimizer.plugins.models import PluginCode, PluginLimits, failure

from . import count_only


class ReadyOnlySupervisor(PluginSupervisor):
    """Stricter staging admission: never wait for startup in a request."""
    def __init__(self):
        super().__init__(PluginLimits(plugin_max_concurrency=1, plugin_max_queue_depth=0,
            plugin_execution_timeout_ms=2000, max_ipc_bytes=2*1024*1024))

    def ready(self):
        with self._condition:
            return (not self._closed.is_set() and self._inflight == 0
                    and any(worker.process.is_alive() for worker in self._idle))

    def _lease_idle(self, deadline, cancelled):
        with self._condition:
            if self._closed.is_set() or (cancelled and cancelled.is_set()) or monotonic() >= deadline:
                return None
            worker = self._idle.pop(0) if self._idle else None
            self._condition.notify_all()
        if worker is not None and not worker.process.is_alive():
            self._stop_idle(worker)
            return None
        return worker

    def call(self, spec, value, **kwargs):
        if type(spec) is not PluginSpec or (spec.module, spec.function) != ('mini_worker', 'transform'):
            raise ValueError('MINI_CALLBACK_FORBIDDEN')
        if not self.ready():
            return failure(PluginCode.CAPACITY_EXHAUSTED, spec.plugin_type, 0)
        return super().call(spec, value, **kwargs)


def proof(original, transformed, before, after, elapsed_ms=100, *, ready=True, quality='PASS'):
    return count_only.qualify(original, transformed, before, after,
        added_ms=elapsed_ms, capacity_ready=ready, quality=quality)
