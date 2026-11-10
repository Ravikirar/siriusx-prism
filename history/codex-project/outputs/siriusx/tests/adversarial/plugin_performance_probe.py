"""Local TEST DATA benchmark. Output is numeric execution metadata only."""
from concurrent.futures import ThreadPoolExecutor
import json
import multiprocessing
from pathlib import Path
from statistics import median
import sys
from time import monotonic, perf_counter, sleep

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from siriusx_optimizer.plugins import PluginSupervisor, PluginSpec, PluginLimits, PluginCode
from siriusx_optimizer.tokenization import HeuristicTokenCounter


def measure(operation, count):
    values = []
    for _ in range(count):
        start = perf_counter()
        operation()
        values.append((perf_counter() - start) * 1000)
    return {"samples": count, "median_ms": round(median(values), 3), "max_ms": round(max(values), 3)}


def main():
    echo = PluginSpec(module="adversarial.isolation_fixtures", function="echo")
    hang = PluginSpec(module="adversarial.isolation_fixtures", function="sleep_forever")
    counter = HeuristicTokenCounter()
    before = {child.pid for child in multiprocessing.active_children()}
    results = {"trusted_internal": measure(lambda: counter.count("synthetic TEST DATA " * 50), 1000)}
    with PluginSupervisor(PluginLimits(plugin_max_concurrency=1, plugin_max_queue_depth=0,
            plugin_execution_timeout_ms=500)) as supervisor:
        def healthy():
            assert supervisor.call(echo, {"test_data": True}).success
        def timeout():
            assert supervisor.call(hang, {}).failure.code is PluginCode.EXECUTION_TIMEOUT
        results["isolated_normal"] = measure(healthy, 10)
        results["timeout"] = measure(timeout, 3)
        with ThreadPoolExecutor(max_workers=1) as caller:
            task = caller.submit(supervisor.call, hang, {})
            deadline = monotonic() + 2
            while supervisor.stats()["started"] < 14:
                assert monotonic() < deadline
                sleep(0.005)
            def saturated():
                assert supervisor.call(echo, {}).failure.code is PluginCode.CAPACITY_EXHAUSTED
            results["saturation"] = measure(saturated, 100)
            assert task.result(2).failure.code is PluginCode.EXECUTION_TIMEOUT
        healthy()
        stats = supervisor.stats()
        results["recovery"] = {"spawned": stats["spawned"], "reaped": stats["reaped"],
            "live_worker_count": len(stats["live_worker_pids"]), "inflight": stats["inflight"]}
    results["child_count_restored"] = {child.pid for child in multiprocessing.active_children()} == before
    print(json.dumps(results, sort_keys=True))


if __name__ == "__main__":
    multiprocessing.freeze_support()
    main()
