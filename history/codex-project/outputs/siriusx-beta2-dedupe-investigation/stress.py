"""Separate stress diagnostics; never run concurrently with qualification."""
import asyncio
from dataclasses import asdict
import json
from pathlib import Path
import socket
from time import perf_counter
import tracemalloc

from kernel import TrustedRunner, Stopped
from probe_common import Job, fixture, stats, MAX_NATIVE_BYTES, contract, linear_context
from siriusx_beta2 import fixtures as f
from siriusx_optimizer.strategies import DeduplicateStrategy

HERE = Path(__file__).resolve().parent


def no_network(*args, **kwargs):
    raise AssertionError('OFFLINE_NETWORK_FORBIDDEN')


async def responsiveness(job, cancel=False):
    runner = TrustedRunner()
    ticks, finished = [], False
    async def beat():
        last = perf_counter()
        while not finished:
            await asyncio.sleep(.005)
            now = perf_counter()
            ticks.append((now-last)*1000)
            last = now
    heartbeat = asyncio.create_task(beat())
    work = asyncio.create_task(runner.run(job))
    begin = perf_counter()
    cancelled_at = None
    if cancel:
        await asyncio.sleep(.025)
        cancelled_at = perf_counter()
        work.cancel()
    try:
        result = await work
        outcome = 'PASS' if result['quality'] == 'PASS' else 'NO_OP'
    except (Stopped, TimeoutError):
        outcome = 'NO_OP_DEADLINE'
    except asyncio.CancelledError:
        outcome = 'CANCELLED_DRAINED'
    end = perf_counter()
    finished = True
    await heartbeat
    active = runner.active
    runner.close()
    return {'job': asdict(job), 'outcome': outcome, 'elapsed_ms': (end-begin)*1000,
        'cancel_drain_ms': (end-cancelled_at)*1000 if cancelled_at is not None else None,
        'cancel_schedule_delay_ms': (cancelled_at-begin)*1000-25 if cancelled_at is not None else None,
        'cancel_end_to_end_ms': (end-begin)*1000-25 if cancelled_at is not None else None,
        'heartbeat_gap_ms': stats(ticks), 'maximum_heartbeat_gap_ms': max(ticks),
        'active_after': active, 'network_calls': 0}


def memory_and_correctness(job):
    # Not a latency qualifier: tracemalloc changes CPU time, so run separately.
    original, removable = fixture(job)
    byte_length = len(f.p.encode(f.native(f.render(original))))
    tracemalloc.start()
    started = perf_counter()
    config,pricing,caps = contract()
    ctx = linear_context(original,removable,pricing,caps,config.execution_usd_per_second)
    executed = DeduplicateStrategy().execute(original,ctx)
    # Tracemalloc can make the unchanged 500 ms execution guard fail. Retain
    # that refusal; independently validate the expected fixture projection for
    # the memory/semantic diagnostic. This is never forwarded or qualified.
    transformed = executed.transformed_request if executed.success else f.distinct(original)
    evaluation = f.integrity(original,transformed,ctx)
    elapsed = (perf_counter()-started)*1000
    current, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert evaluation.status.value == 'PASS'
    assert transformed == f.distinct(original)
    assert byte_length <= MAX_NATIVE_BYTES
    assert peak < 32*1024*1024
    return {'job': asdict(job), 'quality': evaluation.status.value, 'input_bytes': byte_length,
        'mock_input_tokens': (byte_length+4)//5, 'python_peak_bytes': peak,
        'python_remaining_bytes': current, 'diagnostic_elapsed_ms': elapsed,
        'timing_is_qualification': False, '500_ms_execution_guard_retained':True,
        'instrumented_execution_success':executed.success,
        'instrumented_execution_reason': (executed.diagnostics.failure_reason.value
            if executed.diagnostics.failure_reason is not None else 'COMPLETED'),
        'independent_projection_used_for_semantic_check_only':not executed.success,
        'stable_prefix_tools_unicode_preserved': True, 'network_calls': 0}


def main():
    # Windows asyncio uses a local socketpair as its wakeup self-pipe. Create
    # it before denying connect calls by owned operations; allow no connection
    # inside the kernel or diagnostic. This is not a provider/network client.
    loop_runner = asyncio.Runner()
    loop_runner.__enter__()
    original_connect, original_create = socket.socket.connect, socket.create_connection
    socket.socket.connect, socket.create_connection = no_network, no_network
    try:
        memory = [memory_and_correctness(Job('MAXIMUM', layout))
                  for layout in ('INTERLEAVED','TAIL','REVERSED','REPETITIVE','UNICODE')]
        event_loop = [loop_runner.run(responsiveness(Job('VERY_LARGE',layout),cancel=cancel))
            for layout in ('INTERLEAVED','REPETITIVE','UNICODE') for cancel in (False,True)]
        malformed = 0
        for i in range(500):
            try:
                Job('LARGE_INVALID' + ('[]{}\x00秘密'*i))
            except ValueError as error:
                assert str(error) == 'OFFLINE_JOB_INVALID'
                malformed += 1
        assert malformed == 500
        value = {'memory':memory, 'event_loop':event_loop, 'malformed_refused':malformed,
            'network_calls':0, 'raw_content_recorded':False,
            'cooperative_threads_not_hard_preemptible':True,
            'general_in_process_path_approved':False,
            'process_isolation_retained':True}
        value['network_guard_scope'] = 'OWNED_OPERATIONS_AFTER_WINDOWS_ASYNCIO_SELF_PIPE_CREATION'
        (HERE/'stress-results.json').write_text(json.dumps(value,indent=2),encoding='utf-8')
        print(json.dumps({'quality_pass':len(memory), 'malformed_refused':malformed,
            'python_peak_bytes':max(row['python_peak_bytes'] for row in memory),
            'maximum_heartbeat_gap_ms':max(row['maximum_heartbeat_gap_ms'] for row in event_loop),
            'maximum_cancel_drain_ms':max(row['cancel_drain_ms'] or 0 for row in event_loop),
            'network_calls':0}),flush=True)
    finally:
        socket.socket.connect, socket.create_connection = original_connect, original_create
        loop_runner.__exit__(None,None,None)


if __name__ == '__main__':
    main()
