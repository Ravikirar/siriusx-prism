"""Temporary TEST DATA lifecycle timing probe for the cross-platform gate."""
from concurrent.futures import ThreadPoolExecutor
import json
import multiprocessing
import os
from pathlib import Path
import statistics
import sys
import threading
import time

ROOT = Path(r"C:\Users\Admin\Documents\Codex\2026-09-26\https-chatgpt-com-share-6ab730e7-0e6c\outputs\siriusx")
TESTS = ROOT / "tests"
sys.path[:0] = [str(ROOT), str(TESTS)]
os.environ["PYTHONPATH"] = os.pathsep.join([str(ROOT), str(TESTS), os.environ.get("PYTHONPATH", "")])

from siriusx_optimizer.plugins import PluginSupervisor, PluginSpec, PluginLimits, PluginCode
from fastapi.testclient import TestClient
from siriusx_optimizer.gateway.app import create_app

MODULE = "adversarial.isolation_fixtures"
MAX_THREADS = 0


def sample_threads():
    global MAX_THREADS
    count = threading.active_count()
    MAX_THREADS = max(MAX_THREADS, count)
    return count


def wait_for(predicate, timeout=10):
    deadline = time.monotonic() + timeout
    while not predicate():
        if time.monotonic() >= deadline:
            raise AssertionError("worker lifecycle timed out")
        sample_threads()
        time.sleep(0.005)


def make_spec(name):
    return PluginSpec(module=MODULE, function=name)


def limits(timeout=1000, concurrency=1, queue=0):
    return PluginLimits(plugin_max_concurrency=concurrency, plugin_max_queue_depth=queue,
        plugin_execution_timeout_ms=timeout)


def close_and_check(supervisor, before):
    supervisor.close()
    stats = supervisor.stats()
    assert stats["spawned"] == stats["reaped"]
    assert not stats["live_worker_pids"] and not stats["idle_worker_pids"]
    assert {child.pid for child in multiprocessing.active_children()} == before


def main():
    global MAX_THREADS
    MAX_THREADS = sample_threads()
    results = {"os": "Windows", "python": sys.version.split()[0], "startup_benchmarks": {}}

    for size, label in ((1, "first_worker_ready_ms"), (4, "full_pool_ready_ms")):
        before = {child.pid for child in multiprocessing.active_children()}
        service = PluginSupervisor(limits())
        started = time.perf_counter()
        service.startup(warm_workers=size, timeout_seconds=15)
        results["startup_benchmarks"][label] = round((time.perf_counter() - started) * 1000, 2)
        assert len(service.stats()["idle_worker_pids"]) == size
        close_and_check(service, before)

    before = {child.pid for child in multiprocessing.active_children()}
    service = PluginSupervisor(limits(timeout=1500))
    service.startup(warm_workers=1)
    callback_ms = []
    replacement_ms = None
    for index in range(15):
        started = time.perf_counter()
        result = service.call(make_spec("echo"), {"case": index})
        callback_ms.append((time.perf_counter() - started) * 1000)
        assert result.success
        started = time.perf_counter()
        wait_for(lambda: len(service.stats()["idle_worker_pids"]) >= 2 and service.stats()["warming"] == 0)
        if replacement_ms is None:
            replacement_ms = (time.perf_counter() - started) * 1000
    results["startup_benchmarks"].update({
        "replacement_worker_ready_ms": round(replacement_ms, 2),
        "warm_callback_median_ms": round(statistics.median(callback_ms), 2),
        "warm_callback_max_ms": round(max(callback_ms), 2),
    })
    started = time.perf_counter()
    timed = service.call(make_spec("sleep_forever"), {}, timeout_ms=200)
    assert timed.failure is not None and timed.failure.code is PluginCode.EXECUTION_TIMEOUT
    results["startup_benchmarks"]["timeout_path_ms"] = round((time.perf_counter() - started) * 1000, 2)
    close_and_check(service, before)

    before = {child.pid for child in multiprocessing.active_children()}
    service = PluginSupervisor(limits(timeout=300, concurrency=1))
    service.startup(warm_workers=1)
    with ThreadPoolExecutor(max_workers=1) as pool:
        active = pool.submit(service.call, make_spec("sleep_forever"), {})
        wait_for(lambda: service.stats()["started"] >= 1)
        saturated = service.call(make_spec("echo"), {})
        assert saturated.failure is not None and saturated.failure.code is PluginCode.CAPACITY_EXHAUSTED
        timeout = active.result(timeout=2)
        assert timeout.failure is not None and timeout.failure.code is PluginCode.EXECUTION_TIMEOUT
        started = time.perf_counter()
        wait_for(lambda: len(service.stats()["idle_worker_pids"]) >= 2 and service.stats()["warming"] == 0)
        assert service.call(make_spec("echo"), {"recovered": True}).success
        results["startup_benchmarks"]["saturation_recovery_ms"] = round((time.perf_counter() - started) * 1000, 2)
    close_and_check(service, before)

    cycles = []
    for _ in range(10):
        before = {child.pid for child in multiprocessing.active_children()}
        started = time.perf_counter()
        with TestClient(create_app()) as client:
            assert client.get("/__lifecycle_probe__").status_code == 404
        cycles.append((time.perf_counter() - started) * 1000)
        assert {child.pid for child in multiprocessing.active_children()} == before
        sample_threads()
    results["gateway_cycles"] = {"count": len(cycles), "median_startup_shutdown_ms": round(statistics.median(cycles), 2),
        "max_ms": round(max(cycles), 2)}
    results["thread_bounds"] = {"baseline": 1, "peak": MAX_THREADS, "after": sample_threads()}
    print(json.dumps(results, sort_keys=True))


if __name__ == "__main__":
    main()
