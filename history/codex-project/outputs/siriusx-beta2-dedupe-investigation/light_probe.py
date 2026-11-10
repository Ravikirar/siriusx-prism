"""Optional coarse instrumentation. No tracing, recursive spans or text output."""
from contextlib import contextmanager
from time import perf_counter

import siriusx_optimizer.strategies.base as base
from siriusx_optimizer.plugins.supervisor import PluginSupervisor
import siriusx_optimizer.plugins.supervisor as supervisor_module
from siriusx_beta2 import fixtures as f
from probe_common import Timings
from kernel import transform as old_transform


@contextmanager
def observe_core(values):
    original_invoke, original_inspect, original_reprice = base.invoke_method, base.inspect_structure, base.revalidate_economics
    inspection_calls = 0
    def invoke(instance, name, *args, **kwargs):
        if name == '_transform':
            start = perf_counter()
            try:
                return original_invoke(instance, name, *args, **kwargs)
            finally:
                values['duplicate_transform_only'] = (perf_counter() - start) * 1000
        return original_invoke(instance, name, *args, **kwargs)
    def inspect(*args, **kwargs):
        nonlocal inspection_calls
        inspection_calls += 1
        label = 'original_validation_token_count' if inspection_calls == 1 else 'token_recount_worker'
        start = perf_counter()
        try:
            return original_inspect(*args, **kwargs)
        finally:
            values[label] = values.get(label, 0) + (perf_counter() - start) * 1000
    def reprice(*args, **kwargs):
        start = perf_counter()
        try:
            return original_reprice(*args, **kwargs)
        finally:
            values['post_transform_repricing_worker'] = (perf_counter() - start) * 1000
    base.invoke_method, base.inspect_structure, base.revalidate_economics = invoke, inspect, reprice
    originals = []
    for name, label in (('evaluate_representation', 'deterministic_quality_checks'),
                        ('verify_transform', 'integrity_transform_proof'),
                        ('distinct', 'canonical_duplicate_detection'),
                        ('validate_tool_transform', 'integrity_tools'),
                        ('analyze_request', 'context_original_analysis'),
                        ('inspect_structure', 'context_projected_analysis')):
        original = getattr(f, name)
        originals.append((name, original))
        def wrapper(function, tag):
            def call(*args, **kwargs):
                started = perf_counter()
                try:
                    return function(*args, **kwargs)
                finally:
                    values[tag] = values.get(tag, 0) + (perf_counter()-started)*1000
            return call
        setattr(f, name, wrapper(original, label))
    try:
        yield
    finally:
        base.invoke_method, base.inspect_structure, base.revalidate_economics = original_invoke, original_inspect, original_reprice
        for name, original in originals:
            setattr(f, name, original)


def transform(value):
    observations = {}
    with observe_core(observations):
        result = old_transform(value)
    result['timings'].update(observations)
    return result


class ConnectionProbe:
    def __init__(self, connection, timings):
        self.connection, self.timings, self.receives = connection, timings, 0
    def send_bytes(self, value):
        with self.timings.span('ipc_send'):
            return self.connection.send_bytes(value)
    def recv_bytes(self, maximum=None):
        label = 'worker_module_load_wait' if self.receives == 0 else 'worker_result_wait'
        self.receives += 1
        with self.timings.span(label):
            return self.connection.recv_bytes(maximum)
    def close(self):
        return self.connection.close()
    def poll(self, timeout=0):
        return self.connection.poll(timeout)


class ObservedSupervisor(PluginSupervisor):
    def _lease_idle(self, deadline, cancelled):
        with self.timings.span('worker_lease_startup'):
            idle = super()._lease_idle(deadline, cancelled)
        if idle:
            idle.connection = ConnectionProbe(idle.connection, self.timings)
        return idle

    def _stop(self, job, code):
        with self.timings.span('worker_cleanup'):
            return super()._stop(job, code)

    def call(self, *args, **kwargs):
        self.timings = Timings()
        encode, decode = supervisor_module.encode, supervisor_module.decode
        def encoded(*args, **kwargs):
            with self.timings.span('request_serialization'):
                return encode(*args, **kwargs)
        def decoded(*args, **kwargs):
            with self.timings.span('result_deserialization'):
                return decode(*args, **kwargs)
        supervisor_module.encode, supervisor_module.decode = encoded, decoded
        start = perf_counter()
        try:
            return super().call(*args, **kwargs)
        finally:
            supervisor_module.encode, supervisor_module.decode = encode, decode
            self.timings.values['supervisor_total'] = (perf_counter() - start) * 1000
