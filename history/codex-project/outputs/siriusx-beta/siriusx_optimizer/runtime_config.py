"""Typed deployment settings. Configuration errors never echo values or paths."""
from dataclasses import dataclass, field, replace
from pathlib import Path
from collections.abc import Mapping
import json
import os
import re
from .config import default_policy
from .enums import PrivacyStatus
from .contracts import ProviderCapabilities
from .pricing import PricingSchedule
from .provider_registry import ProviderRegistry
from .plugins.models import PluginLimits
from .gateway.budgets import ExecutionBudgets
from .gateway.providers import GatewayProviders, ProviderRoute
from .gateway.security import SecurityPolicy


class ConfigurationError(ValueError):
    def __init__(self):
        super().__init__("CONFIGURATION_INVALID")


def _json(text):
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ConfigurationError()
            result[key] = value
        return result
    def invalid(value):
        raise ConfigurationError()
    return json.loads(text, object_pairs_hook=pairs, parse_constant=invalid)


def _bool(env, key, default=False):
    value = env.get(key, "true" if default else "false")
    if value not in {"true", "false"}:
        raise ConfigurationError()
    return value == "true"


def _integer(env, key, default, minimum, maximum):
    value = env.get(key, str(default))
    if not re.fullmatch(r"[0-9]{1,9}", value, re.ASCII) or not minimum <= int(value) <= maximum:
        raise ConfigurationError()
    return int(value)


@dataclass(frozen=True, slots=True)
class RuntimeConfig:
    registry_path: Path = field(repr=False)
    allowed_routes: frozenset[tuple[str, str]]
    privacy_status: PrivacyStatus = PrivacyStatus.UNKNOWN
    worker_concurrency: int = 2
    worker_warm_pool: int = 4
    queue_depth: int = 8
    execution_timeout_ms: int = 750
    budgets: ExecutionBudgets = ExecutionBudgets()
    telemetry_enabled: bool = False
    telemetry_destination: Path | None = field(default=None, repr=False)
    log_level: str = "INFO"
    dashboard_enabled: bool = True
    bind_host: str = "0.0.0.0"
    bind_port: int = 8080
    shutdown_seconds: int = 20
    allow_semantic_compression: bool = False
    allow_model_routing: bool = False
    allow_native_compaction: bool = False
    allow_context_pruning: bool = False

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None):
        env = os.environ if env is None else env
        result = None
        failed = False
        try:
            registry = env.get("SIRIUSX_REGISTRY_PATH", "")
            if not registry or len(registry) > 1024:
                raise ConfigurationError()
            routes = _json(env.get("SIRIUSX_ALLOWED_ROUTES", "[]"))
            if type(routes) is not list or len(routes) > 128 or any(type(r) is not list or len(r) != 2 or
                    any(type(v) is not str or not re.fullmatch(r"[A-Za-z0-9_.:/-]{1,128}", v, re.ASCII) for v in r) for r in routes):
                raise ConfigurationError()
            allowed = frozenset(tuple(r) for r in routes)
            if len(allowed) != len(routes):
                raise ConfigurationError()
            privacy = PrivacyStatus(env.get("SIRIUSX_PRIVACY_STATUS", "UNKNOWN"))
            warm = _integer(env, "SIRIUSX_WORKER_WARM_POOL", 4, 2, 8)
            concurrency = _integer(env, "SIRIUSX_WORKER_CONCURRENCY", 2, 1, 8)
            if concurrency > warm:
                raise ConfigurationError()
            telemetry = _bool(env, "SIRIUSX_TELEMETRY_ENABLED")
            destination = env.get("SIRIUSX_TELEMETRY_DESTINATION", "")
            if telemetry and (not destination or not Path(destination).is_absolute()):
                raise ConfigurationError()
            level = env.get("SIRIUSX_LOG_LEVEL", "INFO")
            host = env.get("SIRIUSX_BIND_HOST", "0.0.0.0")
            if level not in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"} or host not in {"0.0.0.0", "127.0.0.1", "::"}:
                raise ConfigurationError()
            budget = {name: _integer(env, "SIRIUSX_" + name.upper(), default, 1, 60000) for name, default in (
                ("analyzer_max_ms", 1000), ("planner_max_ms", 500), ("optimizer_max_ms", 1000),
                ("evaluator_max_ms", 1000), ("total_optimization_max_ms", 3000))}
            result = cls(Path(registry), allowed, privacy, concurrency, warm,
                _integer(env, "SIRIUSX_QUEUE_DEPTH", 8, 0, 256),
                _integer(env, "SIRIUSX_EXECUTION_TIMEOUT_MS", 750, 1, 60000), ExecutionBudgets(**budget),
                telemetry, Path(destination) if telemetry else None, level,
                _bool(env, "SIRIUSX_DASHBOARD_ENABLED", True), host,
                _integer(env, "SIRIUSX_BIND_PORT", 8080, 1, 65535),
                _integer(env, "SIRIUSX_SHUTDOWN_SECONDS", 20, 5, 60),
                _bool(env, "SIRIUSX_ALLOW_SEMANTIC_COMPRESSION"), _bool(env, "SIRIUSX_ALLOW_MODEL_ROUTING"),
                _bool(env, "SIRIUSX_ALLOW_NATIVE_COMPACTION"), _bool(env, "SIRIUSX_ALLOW_CONTEXT_PRUNING"))
        except Exception:
            failed = True
        if failed or result is None:
            raise ConfigurationError() from None
        return result

    def services(self):
        failed = False
        result = None
        try:
            if not self.registry_path.is_file() or self.registry_path.stat().st_size > 1024 * 1024:
                raise ConfigurationError()
            data = _json(self.registry_path.read_text(encoding="utf-8"))
            if type(data) is not dict or set(data) != {"description", "providers"} or type(data["providers"]) is not list or not 1 <= len(data["providers"]) <= 128:
                raise ConfigurationError()
            registry = ProviderRegistry()
            routes = []
            for entry in data["providers"]:
                if type(entry) is not dict or set(entry) != {"pricing", "capabilities", "route"}:
                    raise ConfigurationError()
                pricing = PricingSchedule(**entry["pricing"])
                capabilities = ProviderCapabilities.from_dict(entry["capabilities"])
                route = ProviderRoute(**entry["route"])
                registry.register(pricing, capabilities)
                if (route.provider, route.model) != (pricing.provider, pricing.model):
                    raise ConfigurationError()
                routes.append(route)
            providers = GatewayProviders(registry, tuple(routes))
            if not self.allowed_routes <= set(registry.keys()):
                raise ConfigurationError()
            policy = replace(default_policy(), allow_semantic_compression=self.allow_semantic_compression,
                allow_model_routing=self.allow_model_routing, allow_native_compaction=self.allow_native_compaction,
                allow_context_pruning=self.allow_context_pruning)
            security = SecurityPolicy(privacy_status=self.privacy_status, allowed_routes=self.allowed_routes)
            limits = PluginLimits(plugin_max_concurrency=self.worker_concurrency, plugin_max_queue_depth=self.queue_depth,
                plugin_execution_timeout_ms=self.execution_timeout_ms)
            if self.telemetry_enabled and (self.telemetry_destination is None or not self.telemetry_destination.parent.is_dir() or
                    not os.access(self.telemetry_destination.parent, os.W_OK)):
                raise ConfigurationError()
            result = providers, security, policy, limits
        except Exception:
            failed = True
        if failed or result is None:
            raise ConfigurationError() from None
        return result
