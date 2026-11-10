"""Execution classification and fixed, content-blind outcome metadata."""
from dataclasses import dataclass, field
from enum import StrEnum
import re
from ..contracts import Contract
from ..numeric import sane_number


class ExecutionKind(StrEnum):
    NATIVE_ASYNC = "NATIVE_ASYNC"
    TRUSTED_FAST_SYNC = "TRUSTED_FAST_SYNC"
    BLOCKING_SYNC = "BLOCKING_SYNC"


class PluginType(StrEnum):
    COMPRESSOR = "COMPRESSOR"
    NATIVE_COMPACTOR = "NATIVE_COMPACTOR"
    EVALUATOR = "EVALUATOR"
    ESTIMATOR = "ESTIMATOR"
    TOKENIZER = "TOKENIZER"
    EXTENSION = "EXTENSION"


class PluginCode(StrEnum):
    CALLBACK_NOT_ISOLATABLE = "CALLBACK_NOT_ISOLATABLE"
    CALLBACK_PREPARATION_TIMEOUT = "CALLBACK_PREPARATION_TIMEOUT"
    CALLBACK_CAPACITY_EXHAUSTED = "CALLBACK_CAPACITY_EXHAUSTED"
    CAPACITY_EXHAUSTED = "PLUGIN_CAPACITY_EXHAUSTED"
    EXECUTION_TIMEOUT = "PLUGIN_EXECUTION_TIMEOUT"
    WORKER_FAILED = "PLUGIN_WORKER_FAILED"
    INVALID_RESULT = "PLUGIN_INVALID_RESULT"
    SERIALIZATION_FAILED = "PLUGIN_SERIALIZATION_FAILED"
    CANCELLED = "PLUGIN_CANCELLED"
    SHUTDOWN = "PLUGIN_SHUTDOWN"
    CLEANUP_FAILED = "PLUGIN_CLEANUP_FAILED"


class DurationBucket(StrEnum):
    SHORT = "<100ms"
    MEDIUM = "100-499ms"
    LONG = "500-1999ms"
    VERY_LONG = "2000ms+"


@dataclass(frozen=True, slots=True, kw_only=True)
class PluginLimits:
    plugin_max_concurrency: int = 2
    plugin_max_queue_depth: int = 8
    plugin_execution_timeout_ms: float = 750
    max_ipc_bytes: int = 16 * 1024 * 1024
    callback_prepare_timeout_ms: float = 100

    def __post_init__(self):
        for name, minimum, maximum in (("plugin_max_concurrency", 1, 32), ("plugin_max_queue_depth", 0, 256),
                ("max_ipc_bytes", 1024, 64 * 1024 * 1024)):
            if type(getattr(self, name)) is not int:
                raise ValueError("Integer plugin limit required")
            sane_number(getattr(self, name), minimum=minimum, maximum=maximum)
        if type(self.plugin_execution_timeout_ms) not in (int, float):
            raise ValueError("Numeric plugin timeout required")
        sane_number(self.plugin_execution_timeout_ms, minimum=1, maximum=60000)
        if type(self.callback_prepare_timeout_ms) not in (int, float):
            raise ValueError("Numeric preparation timeout required")
        sane_number(self.callback_prepare_timeout_ms, minimum=0.001, maximum=60000)


@dataclass(frozen=True, slots=True, kw_only=True)
class PluginSpec:
    """Trusted importable code reference; never constructed from request fields.

    Handler accepts one plain JSON value and returns one plain JSON value.
    Configuration and request data are delivered only over IPC, never argv.
    """
    module: str
    function: str
    plugin_type: PluginType = PluginType.EXTENSION
    execution_kind: ExecutionKind = field(default=ExecutionKind.BLOCKING_SYNC, init=False)

    def __post_init__(self):
        for value in (self.module, self.function):
            if type(value) is not str or len(value) > 128 or not re.fullmatch(r"[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*", value, re.ASCII):
                raise ValueError("Trusted importable plugin identifier required")
        if type(self.plugin_type) is not PluginType:
            raise ValueError("Typed plugin category required")


@dataclass(frozen=True, slots=True, kw_only=True)
class PluginFailure(Contract):
    code: PluginCode
    plugin_type: PluginType
    duration_bucket: DurationBucket
    timeout: bool
    capacity_exhausted: bool


@dataclass(frozen=True, slots=True, kw_only=True)
class PluginOutcome:
    """Caller-owned ephemeral output, intentionally no serialization interface."""
    success: bool
    value: object = field(default=None, repr=False)
    failure: PluginFailure | None = None


def failure(code, plugin_type, milliseconds):
    bucket = (DurationBucket.SHORT if milliseconds < 100 else DurationBucket.MEDIUM if milliseconds < 500 else
        DurationBucket.LONG if milliseconds < 2000 else DurationBucket.VERY_LONG)
    return PluginOutcome(success=False, failure=PluginFailure(code=code, plugin_type=plugin_type,
        duration_bucket=bucket, timeout=code in {PluginCode.EXECUTION_TIMEOUT, PluginCode.CALLBACK_PREPARATION_TIMEOUT},
        capacity_exhausted=code in {PluginCode.CAPACITY_EXHAUSTED, PluginCode.CALLBACK_CAPACITY_EXHAUSTED}))
