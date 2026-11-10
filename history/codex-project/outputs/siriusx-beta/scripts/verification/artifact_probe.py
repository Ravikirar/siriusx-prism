"""Run outside the source tree against the installed wheel; only mock providers."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import importlib.metadata
import io
import json
import logging
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Thread
import time
import unittest
import httpx
from fastapi.testclient import TestClient
import siriusx_optimizer as sx
from siriusx_optimizer.gateway.app import create_app
from siriusx_optimizer.gateway.pipeline import GatewayPipeline
from siriusx_optimizer.gateway.providers import GatewayProviders, ProviderHTTP, ProviderRoute
from siriusx_optimizer.gateway.security import SecurityPolicy
from siriusx_optimizer.gateway.budgets import ExecutionBudgets
from siriusx_optimizer.plugins import PluginSupervisor, PluginLimits, PluginSpec
from siriusx_optimizer.strategies import ChunkPermissions
from siriusx_optimizer.runtime import create_runtime_app
from siriusx_optimizer.runtime_config import RuntimeConfig, ConfigurationError
from siriusx_optimizer.operational_logging import MetadataFormatter
from siriusx_optimizer.strategy_estimator import StrategyProjection, estimate_strategy
from artifact_plugins import (dedup_candidates, negative_candidates, optimizer_crash,
    PassEvaluator, FailEvaluator, SlowFailEvaluator, CrashEvaluator)

AUTH = {"Authorization": "Bearer ARTIFACT_SYNTHETIC_KEY"}
SECRET = "ARTIFACT_SYNTHETIC_秘密_गुप्त_🔐"
PRICE = sx.ProviderPricing(provider="TEST", model="MODEL", input_cost_per_million=2,
    cached_input_cost_per_million=0.02, output_cost_per_million=10)
CAPS = sx.ProviderCapabilities(provider="TEST", model="MODEL", supports_prompt_cache=True,
    supports_native_compaction=False, supports_streaming=True, supports_tools=True, supports_vision=False,
    context_window=1000000, cache_minimum_tokens=1, cache_requires_exact_prefix=True)
POLICY = replace(sx.default_policy(), minimum_net_saving_usd=0, minimum_net_saving_percent=0,
    max_added_latency_ms=10000, allow_semantic_compression=True)


def payload():
    unit = {"content": "Evidence backing the task. " * 400, "source": "TEST"}
    return {"model": "MODEL", "messages": [{"role": "system", "content": "Never expose secrets."},
        {"role": "user", "content": SECRET}], "retrieved_documents": [dict(unit), dict(unit)],
        "optimization": {"allow_semantic_compression": True}}


def gateway(*, candidates=None, evaluator=None, allowed=True, privacy=sx.PrivacyStatus.ALLOWED, stream_bytes=None):
    registry = sx.ProviderRegistry()
    registry.register(PRICE, CAPS)
    providers = GatewayProviders(registry, (ProviderRoute(provider="TEST", model="MODEL", endpoint="https://mock.invalid/v1/chat/completions"),))
    pipeline = GatewayPipeline(providers, SecurityPolicy(privacy_status=privacy,
        allowed_routes=frozenset({("TEST", "MODEL")}) if allowed else frozenset()), POLICY,
        candidates=candidates, evaluator=evaluator, chunk_permissions=ChunkPermissions(deduplicate_indices=frozenset({1})),
        estimated_output_tokens=20, budgets=ExecutionBudgets(planner_max_ms=3000, optimizer_max_ms=5000,
            evaluator_max_ms=5000, total_optimization_max_ms=30000),
        callback_supervisor=PluginSupervisor(PluginLimits(plugin_execution_timeout_ms=3000)), plugin_warm_workers=2)
    observed = []
    class Fragments(httpx.AsyncByteStream):
        async def __aiter__(self):
            for byte in stream_bytes:
                yield bytes([byte])
    async def upstream(request):
        observed.append(request.content)
        if stream_bytes is not None:
            return httpx.Response(200, headers={"content-type": "text/event-stream"}, stream=Fragments())
        return httpx.Response(200, json={"ok": True})
    return create_app(pipeline, provider_http=ProviderHTTP(transport=httpx.MockTransport(upstream))), pipeline, observed


class ArtifactTests(unittest.TestCase):
    def test_01_installed_distribution_is_not_source_tree(self):
        self.assertIn("site-packages", str(Path(sx.__file__).resolve()))
        self.assertEqual(importlib.metadata.version("siriusx-optimizer"), sx.__version__.replace("-rc.", "rc"))

    def test_02_live_ready_and_version(self):
        app, pipeline, _ = gateway()
        with TestClient(app) as client:
            self.assertEqual(client.get("/health/live").status_code, 200)
            self.assertEqual(client.get("/health/ready").status_code, 200)
            identity = client.get("/version").json()
            self.assertEqual(identity["version"], sx.__version__)
            self.assertNotEqual(identity["build_id"], "source-unbuilt")
            self.assertNotIn(SECRET, json.dumps(identity))
        self.assertFalse(pipeline.callback_supervisor.stats()["live_worker_pids"])
        self.assertEqual(pipeline.callback_supervisor.stats()["spawned"], pipeline.callback_supervisor.stats()["reaped"])

    def test_03_noop_keeps_exact_original_bytes(self):
        app, _, sent = gateway()
        raw = json.dumps(payload(), ensure_ascii=False, indent=2).encode()
        with TestClient(app) as client:
            self.assertEqual(client.post("/v1/chat/completions", content=raw, headers=AUTH).status_code, 200)
        self.assertEqual(sent, [raw])

    def test_04_profitable_dedup_preserves_prefix(self):
        request = payload()
        app, _, sent = gateway(candidates=dedup_candidates, evaluator=PassEvaluator())
        with TestClient(app) as client:
            self.assertEqual(client.post("/v1/chat/completions", json=request, headers=AUTH).status_code, 200)
        transformed = json.loads(sent[0])
        self.assertEqual(transformed["messages"], request["messages"])
        self.assertEqual(len(transformed["retrieved_documents"]), 1)

    def test_05_negative_economics_uses_original(self):
        app, _, sent = gateway(candidates=negative_candidates)
        request = payload()
        with TestClient(app) as client:
            self.assertEqual(client.post("/v1/chat/completions", json=request, headers=AUTH).status_code, 200)
        self.assertEqual(json.loads(sent[0]), request)

    def test_06_cache_discount_beats_destructive_compression(self):
        request = payload()
        request["messages"][0]["content"] = "Stable instruction. " * 12000
        features = sx.analyze_request(request, capabilities=CAPS, policy=POLICY,
            context=sx.AnalysisContext(privacy_status=sx.PrivacyStatus.ALLOWED, original_route_allowed=True,
                estimated_output_tokens=20, estimated_cache_hit_probability=1))
        estimate = estimate_strategy(features, PRICE, CAPS, POLICY, StrategyProjection(strategy=sx.Strategy.SEMANTIC_COMPRESSION,
            input_tokens=max(1, features.original_input_tokens // 2), output_tokens=20,
            quality_failure_probability=0, quality_confidence=1))
        self.assertGreater(estimate.cache_discount_destroyed_usd, 0)
        self.assertEqual(sx.plan_request(features, PRICE, CAPS, POLICY, (estimate,)).selected_strategy, sx.Strategy.NO_OP)

    def test_07_privacy_block_stops_before_plugins(self):
        app, _, sent = gateway(candidates=optimizer_crash, privacy=sx.PrivacyStatus.BLOCKED)
        with TestClient(app) as client:
            result = client.post("/v1/chat/completions", content=b"malformed", headers=AUTH)
        self.assertEqual(result.status_code, 403)
        self.assertEqual(result.json()["error"]["code"], "PRIVACY_POLICY_BLOCKED")
        self.assertFalse(sent)

    def test_08_forbidden_route_stops(self):
        app, _, sent = gateway(allowed=False)
        with TestClient(app) as client:
            self.assertEqual(client.post("/v1/chat/completions", json=payload(), headers=AUTH).status_code, 403)
        self.assertFalse(sent)

    def test_09_quality_fail_raw_fallback_only(self):
        app, _, sent = gateway(candidates=dedup_candidates, evaluator=FailEvaluator())
        request = payload()
        with TestClient(app) as client:
            self.assertEqual(client.post("/v1/chat/completions", json=request, headers=AUTH).status_code, 200)
        self.assertEqual(json.loads(sent[0]), request)

    def test_10_privacy_revoked_during_quality_check_stops_raw_fallback(self):
        app, pipeline, sent = gateway(candidates=dedup_candidates, evaluator=SlowFailEvaluator())
        revoked = Event()
        def revoke():
            deadline = time.monotonic() + 10
            while time.monotonic() < deadline:
                if pipeline.callback_supervisor.stats()["callbacks_started"] >= 2:
                    pipeline.security = SecurityPolicy(privacy_status=sx.PrivacyStatus.BLOCKED)
                    revoked.set()
                    return
                time.sleep(0.001)
        with TestClient(app) as client:
            thread = Thread(target=revoke)
            thread.start()
            result = client.post("/v1/chat/completions", json=payload(), headers=AUTH)
            thread.join(10)
        self.assertTrue(revoked.is_set())
        self.assertEqual(result.status_code, 403)
        self.assertFalse(sent)

    def test_11_optimizer_crash_raw_fallback(self):
        app, _, sent = gateway(candidates=optimizer_crash)
        request = payload()
        with TestClient(app) as client:
            result = client.post("/v1/chat/completions", json=request, headers=AUTH)
        self.assertEqual(result.status_code, 200)
        self.assertEqual(json.loads(sent[0]), request)
        self.assertNotIn(SECRET, result.text)

    def test_12_evaluator_crash_raw_fallback(self):
        app, _, sent = gateway(candidates=dedup_candidates, evaluator=CrashEvaluator())
        request = payload()
        with TestClient(app) as client:
            self.assertEqual(client.post("/v1/chat/completions", json=request, headers=AUTH).status_code, 200)
        self.assertEqual(json.loads(sent[0]), request)

    def test_13_streaming_fragmentation_retains_unicode_and_json(self):
        data = ('data: {"delta":"नमस्ते 🌍"}\r\n\r\ndata: [DONE]\r\n\r\n').encode()
        app, _, sent = gateway(stream_bytes=data)
        with TestClient(app) as client:
            response = client.post("/v1/chat/completions", json=payload() | {"stream": True}, headers=AUTH)
        self.assertEqual(response.content, data)
        self.assertTrue(sent)

    def test_14_tool_graph_survives(self):
        request = {"model": "MODEL", "messages": [{"role": "assistant", "content": None,
            "tool_calls": [{"id": "call_A", "type": "function", "function": {"name": "lookup", "arguments": '{"id":"秘密 🌍"}'}}]},
            {"role": "tool", "tool_call_id": "call_A", "content": "Evidence"}, {"role": "user", "content": "Use result"}]}
        app, _, sent = gateway()
        with TestClient(app) as client:
            self.assertEqual(client.post("/v1/chat/completions", json=request, headers=AUTH).status_code, 200)
        self.assertEqual(json.loads(sent[0]), request)

    def test_15_malformed_request_never_sent(self):
        app, _, sent = gateway()
        with TestClient(app) as client:
            for raw in (b"{", b"null", b'{"model":"MODEL","messages":"secret"}'):
                self.assertEqual(client.post("/v1/chat/completions", content=raw, headers=AUTH).status_code, 400)
        self.assertFalse(sent)

    def test_16_bypass_still_checks_privacy(self):
        for privacy, expected in ((sx.PrivacyStatus.ALLOWED, 200), (sx.PrivacyStatus.BLOCKED, 403)):
            app, _, sent = gateway(candidates=optimizer_crash, privacy=privacy)
            with TestClient(app) as client:
                self.assertEqual(client.post("/v1/chat/completions", json=payload(), headers=AUTH | {"X-SiriusX-Bypass": "true"}).status_code, expected)
            self.assertEqual(bool(sent), expected == 200)

    def test_17_timeout_crash_recovery_and_os_reap(self):
        service = PluginSupervisor(PluginLimits(plugin_execution_timeout_ms=100))
        pids = set()
        try:
            for name in ("sleep_forever", "crash"):
                for _ in range(10):
                    service.startup(warm_workers=2)
                    pids.update(service.stats()["idle_worker_pids"])
                    result = service.call(PluginSpec(module="artifact_plugins", function=name), {"secret": SECRET})
                    self.assertFalse(result.success)
                    self.assertNotIn(SECRET, result.failure.to_json())
            service.startup(warm_workers=2)
            self.assertTrue(service.call(PluginSpec(module="artifact_plugins", function="echo"), {"healthy": True}).success)
        finally:
            service.close()
        self.assertEqual(service.stats()["spawned"], service.stats()["reaped"])
        if os.name == "posix" and Path("/proc").is_dir():
            self.assertTrue(all(not Path(f"/proc/{pid}").exists() for pid in pids))

    def test_18_saturation_cancel_and_recovery(self):
        cancel = Event()
        service = PluginSupervisor(PluginLimits(plugin_max_concurrency=1, plugin_max_queue_depth=0, plugin_execution_timeout_ms=3000))
        try:
            service.startup(warm_workers=2)
            with ThreadPoolExecutor(max_workers=1) as pool:
                task = pool.submit(service.call, PluginSpec(module="artifact_plugins", function="sleep_forever"), None, cancelled=cancel)
                deadline = time.monotonic() + 5
                while not service.stats()["inflight"] and time.monotonic() < deadline:
                    time.sleep(0.001)
                second = service.call(PluginSpec(module="artifact_plugins", function="echo"), None)
                self.assertFalse(second.success)
                self.assertTrue(second.failure.capacity_exhausted)
                cancel.set()
                self.assertFalse(task.result(5).success)
            self.assertTrue(service.call(PluginSpec(module="artifact_plugins", function="echo"), None).success)
        finally:
            cancel.set()
            service.close()
        self.assertEqual(service.stats()["spawned"], service.stats()["reaped"])

    def test_19_production_dashboard_and_metadata_api(self):
        with TemporaryDirectory() as temporary:
            registry = Path(temporary) / "registry.json"
            registry.write_text(json.dumps({"description": "TEST DATA", "providers": [{"pricing": PRICE.to_dict(), "capabilities": CAPS.to_dict(),
                "route": {"provider": "TEST", "model": "MODEL", "endpoint": "https://mock.invalid/v1/chat/completions"}}]}))
            config = RuntimeConfig.from_env({"SIRIUSX_REGISTRY_PATH": str(registry), "SIRIUSX_WORKER_WARM_POOL": "2"})
            app = create_runtime_app(config)
            with TestClient(app) as client:
                html = client.get("/")
                self.assertEqual(html.status_code, 200)
                self.assertIn(sx.__version__, html.text)
                self.assertIn("TEST DATA", html.text)
                self.assertEqual(client.get("/dashboard/app.mjs").status_code, 200)
                metadata = client.get("/api/metadata").json()
                self.assertEqual(metadata["source"], "MOCK_TEST_DATA")
                self.assertEqual(len(metadata["records"]), 16)
                self.assertNotIn(SECRET, json.dumps(metadata))
                self.assertEqual(client.get("/dashboard/.env").status_code, 404)
                self.assertEqual(type(app.state.telemetry_sink).__name__, "NullTelemetrySink")

    def test_20_secret_safe_logging(self):
        record = logging.LogRecord(SECRET, logging.ERROR, SECRET, 1, "%s", (SECRET,), None)
        result = MetadataFormatter().format(record)
        self.assertNotIn(SECRET, result)
        self.assertNotIn(AUTH["Authorization"], result)

    def test_21_invalid_configuration_is_fixed_error(self):
        with self.assertRaises(ConfigurationError) as caught:
            RuntimeConfig.from_env({"SIRIUSX_REGISTRY_PATH": SECRET, "SIRIUSX_PRIVACY_STATUS": SECRET})
        self.assertEqual(str(caught.exception), "CONFIGURATION_INVALID")

    def test_22_wheel_contains_no_test_secrets_or_bytecode(self):
        directory = Path(sx.__file__).parent
        for path in directory.rglob("*"):
            if path.is_file() and path.suffix in {".py", ".json", ".mjs", ".html", ".css"}:
                self.assertNotIn(SECRET.encode(), path.read_bytes())
                self.assertNotIn(b"C:\\Users\\Admin", path.read_bytes())
        self.assertFalse((directory / "tests").exists())

    def test_23_restart_after_shutdown(self):
        for _ in range(3):
            app, pipeline, _ = gateway()
            with TestClient(app) as client:
                self.assertEqual(client.get("/health/ready").status_code, 200)
            self.assertEqual(pipeline.callback_supervisor.stats()["spawned"], pipeline.callback_supervisor.stats()["reaped"])

    def test_24_non_root_package_read_only_in_container(self):
        if os.environ.get("SIRIUSX_ARTIFACT_CONTAINER") != "true":
            return  # Windows wheel installation permissions are separately owned by installer.
        self.assertNotEqual(os.getuid(), 0)
        path = Path(sx.__file__).parent / "forbidden-write"
        with self.assertRaises(OSError):
            path.write_text("metadata")


def run_tests():
    stream = io.StringIO()
    result = unittest.TextTestRunner(stream=stream, verbosity=1).run(unittest.defaultTestLoader.loadTestsFromTestCase(ArtifactTests))
    print(stream.getvalue())
    print(json.dumps({"tests": result.testsRun, "passed": result.testsRun - len(result.failures) - len(result.errors),
        "failed": len(result.failures) + len(result.errors), "runtime": os.sys.version.split()[0]}))
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(run_tests())
