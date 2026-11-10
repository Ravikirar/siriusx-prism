"""External staging harness; imports no mutable application source.

Credentials and responses exist only in the active run. The immutable gateway
uses its shipped NO_OP path. This harness cannot claim unimplemented phases pass.
"""
from dataclasses import dataclass, asdict
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from time import perf_counter, sleep
from uuid import UUID, uuid4
import argparse
import getpass
import hashlib
import json
import logging
import os
import statistics
import sys
import httpx
from corpus import CORPUS, Case, evaluate

ROOT = Path(__file__).resolve().parent
MODEL = "mercury-2.5"
PROVIDER_ENDPOINT = "https://api.inceptionlabs.ai/v1/chat/completions"
GATEWAY_ENDPOINT = "http://127.0.0.1:8183/v1/chat/completions"
IMAGE_ID = "sha256:08ec96dae5e18e03722d23f4df570f79f4055f3d3f701bafb38802700fb2a0fe"
MILLION = Decimal(1_000_000)
ERRORS = frozenset({"NONE", "HTTP_ERROR", "TIMEOUT", "NETWORK_ERROR", "USAGE_INVALID",
    "STREAM_INVALID", "QUALITY_FAIL", "CAP_REACHED", "PARITY_FAIL", "HARNESS_FAILED"})


class StagingStop(ValueError):
    def __init__(self, code):
        super().__init__(code if code in ERRORS else "HARNESS_FAILED")


def load_config(path=ROOT / "config.json"):
    failed = False
    config = None
    try:
        def pairs(items):
            data = {}
            for key, value in items:
                if key in data:
                    raise ValueError()
                data[key] = value
            return data
        config = json.loads(Path(path).read_text(encoding="utf-8"), object_pairs_hook=pairs)
        required = {"provider", "model", "endpoint", "gateway_url", "maximum_requests",
            "total_spend_ceiling_usd", "per_request_spend_ceiling_usd", "maximum_context_tokens",
            "maximum_completion_tokens", "maximum_request_bytes", "provider_timeout_seconds",
            "request_concurrency", "minimum_request_interval_seconds", "input_cost_per_million_usd", "cached_input_cost_per_million_usd",
            "completion_cost_per_million_usd", "pricing_source", "pricing_checked_date", "pricing_note",
            "allowed_initial_strategies", "active_strategies", "semantic_compression_enabled",
            "model_routing_enabled", "context_pruning_enabled", "native_compaction_enabled"}
        assert type(config) is dict and set(config) == required
        assert config["provider"] == "INCEPTION" and config["model"] == MODEL
        assert config["endpoint"] == PROVIDER_ENDPOINT and config["gateway_url"] == GATEWAY_ENDPOINT
        for key, maximum in (("maximum_requests", 100), ("maximum_context_tokens", 16384),
                             ("maximum_completion_tokens", 128), ("maximum_request_bytes", 12000),
                             ("provider_timeout_seconds", 30)):
            assert type(config[key]) is int and 0 < config[key] <= maximum
        assert type(config["request_concurrency"]) is int and config["request_concurrency"] == 1
        assert type(config["minimum_request_interval_seconds"]) is int and 10 <= config["minimum_request_interval_seconds"] <= 60
        assert config["active_strategies"] == ["NO_OP"]
        assert config["allowed_initial_strategies"] == ["NO_OP", "CACHE_ALIGN", "DEDUPLICATE"]
        for key in ("semantic_compression_enabled", "model_routing_enabled", "context_pruning_enabled", "native_compaction_enabled"):
            assert config[key] is False
        for key in ("total_spend_ceiling_usd", "per_request_spend_ceiling_usd",
                    "input_cost_per_million_usd", "cached_input_cost_per_million_usd", "completion_cost_per_million_usd"):
            assert type(config[key]) is str
            amount = Decimal(config[key])
            assert amount.is_finite() and Decimal(0) < amount <= Decimal(10)
        assert Decimal(config["total_spend_ceiling_usd"]) <= 1
        assert Decimal(config["per_request_spend_ceiling_usd"]) <= Decimal("0.02")
        assert Decimal(config["cached_input_cost_per_million_usd"]) <= Decimal(config["input_cost_per_million_usd"])
        registry = json.loads((ROOT / "registry.json").read_text(encoding="utf-8"))["providers"]
        assert len(registry) == 1
        prices = registry[0]["pricing"]
        assert prices["provider"] == config["provider"] and prices["model"] == config["model"]
        for key, field in (("input_cost_per_million_usd", "input_cost_per_million"),
                           ("cached_input_cost_per_million_usd", "cached_input_cost_per_million"),
                           ("completion_cost_per_million_usd", "output_cost_per_million")):
            assert Decimal(config[key]) == Decimal(prices[field])
    except Exception:
        failed = True
    if failed:
        del config
        raise StagingStop("HARNESS_FAILED") from None
    return config


def provider_cost(config, input_tokens, cached_tokens, completion_tokens):
    for number in (input_tokens, cached_tokens, completion_tokens):
        if type(number) is not int or not 0 <= number <= 10_000_000:
            raise StagingStop("USAGE_INVALID")
    if cached_tokens > input_tokens:
        raise StagingStop("USAGE_INVALID")
    return ((input_tokens - cached_tokens) * Decimal(config["input_cost_per_million_usd"]) +
        cached_tokens * Decimal(config["cached_input_cost_per_million_usd"]) +
        completion_tokens * Decimal(config["completion_cost_per_million_usd"])) / MILLION


def checked_usage(data):
    try:
        count = data["usage"]
        inputs, completions, total = count["prompt_tokens"], count["completion_tokens"], count["total_tokens"]
        # The official reference uses flat counts; FAQ uses nested counts.
        # Require agreement when both appear. Unknown cache usage is not zero.
        cache_counts = []
        if "cached_input_tokens" in count:
            cache_counts.append(count["cached_input_tokens"])
        if "prompt_tokens_details" in count:
            cache_counts.append(count["prompt_tokens_details"]["cached_tokens"])
        if not cache_counts or any(type(n) is not int or n != cache_counts[0] for n in cache_counts):
            raise ValueError()
        cached = cache_counts[0]
        if any(type(n) is not int or not 0 <= n <= 10_000_000 for n in (inputs, completions, total, cached)):
            raise ValueError()
        if cached > inputs or inputs + completions != total:
            raise ValueError()
        reasoning_counts = []
        if "reasoning_tokens" in count:
            reasoning_counts.append(count["reasoning_tokens"])
        if "completion_tokens_details" in count:
            reasoning_counts.append(count["completion_tokens_details"]["reasoning_tokens"])
        if any(type(n) is not int or not 0 <= n <= completions or n != reasoning_counts[0]
               for n in reasoning_counts):
            raise ValueError()
        # Reasoning/cache subsets are already in parent totals, billed once.
        return inputs, cached, completions
    except Exception:
        pass
    raise StagingStop("USAGE_INVALID") from None


class SpendLedger:
    """Pessimistically reserve each call before dispatch, including failed calls.

    Accounting persists across reruns. Unknown usage retains the entire reserve.
    A crash cannot reset the request count or release an unknown reservation.
    """
    def __init__(self, config, path):
        self.config, self.path = config, Path(path)
        self.attempts, self.charged = 0, Decimal(0)
        if self.path.exists():
            try:
                data = json.loads(self.path.read_text())
                assert set(data) == {"attempts", "charged_or_reserved_usd", "model"}
                assert data["model"] == MODEL and type(data["attempts"]) is int and data["attempts"] >= 0
                charged = Decimal(data["charged_or_reserved_usd"])
                assert charged.is_finite() and charged >= 0
                self.attempts, self.charged = data["attempts"], charged
            except Exception:
                raise StagingStop("CAP_REACHED") from None

    def _save(self):
        temporary = self.path.with_suffix(".tmp")
        with temporary.open("w", encoding="utf-8") as file:
            json.dump({"attempts": self.attempts, "charged_or_reserved_usd": str(self.charged), "model": MODEL}, file)
            file.flush()
            os.fsync(file.fileno())
        os.replace(temporary, self.path)

    def reserve(self, payload):
        try:
            assert payload["model"] == MODEL
            assert set(payload) <= {"model", "messages", "temperature", "max_completion_tokens", "stream",
                                    "tools", "tool_choice", "response_format", "stream_options",
                                    "reasoning_effort", "diffusing"}
            assert payload["reasoning_effort"] == "instant" and payload["diffusing"] is False
            assert type(payload["temperature"]) is float and payload["temperature"] == 0.5
            assert type(payload["stream"]) is bool
            if payload["stream"]:
                assert payload["stream_options"] == {"include_usage": True}
            assert type(payload["max_completion_tokens"]) is int and 0 < payload["max_completion_tokens"] <= self.config["maximum_completion_tokens"]
            assert not any(k in payload for k in ("web_search_options", "audio", "service_tier"))
            body = json.dumps(payload, ensure_ascii=False, allow_nan=False).encode("utf-8")
            # Conservative local admission estimate, not an exact tokenizer.
            # Reserve the whole context cap at uncached pricing. The 4096-token
            # framing margin is an assumption checked against returned usage.
            assert len(body) <= self.config["maximum_request_bytes"]
            assert len(body) + 4096 <= self.config["maximum_context_tokens"]
        except Exception:
            raise StagingStop("CAP_REACHED") from None
        reserve = provider_cost(self.config, self.config["maximum_context_tokens"], 0,
                                payload["max_completion_tokens"])
        if (self.attempts >= self.config["maximum_requests"] or reserve > Decimal(self.config["per_request_spend_ceiling_usd"])
                or self.charged + reserve > Decimal(self.config["total_spend_ceiling_usd"])):
            raise StagingStop("CAP_REACHED")
        self.attempts += 1
        self.charged += reserve
        self._save()
        return reserve

    def settle(self, reserve, observed):
        if not observed.is_finite() or observed < 0:
            raise StagingStop("USAGE_INVALID")
        self.charged += observed - reserve
        self._save()
        if observed > reserve or observed > Decimal(self.config["per_request_spend_ceiling_usd"]):
            raise StagingStop("CAP_REACHED")


class SSEBuffer:
    """Frame bytes by complete SSE lines/events, then decode UTF-8 and JSON."""
    def __init__(self):
        self.buffer = bytearray()
        self.lines = []
        self.total_bytes = 0

    def feed(self, chunk):
        self.total_bytes += len(chunk)
        if self.total_bytes > 1_048_576:
            raise StagingStop("STREAM_INVALID")
        self.buffer.extend(chunk)
        events = []
        while b"\n" in self.buffer:
            line, _, remaining = self.buffer.partition(b"\n")
            self.buffer = bytearray(remaining)
            line = bytes(line).removesuffix(b"\r")
            if not line:
                if self.lines:
                    events.append(b"\n".join(self.lines).decode("utf-8", errors="strict"))
                    self.lines.clear()
            elif line.startswith(b"data:"):
                self.lines.append(line[5:].removeprefix(b" "))
            elif line.startswith((b":", b"event:", b"id:", b"retry:")):
                continue
            else:
                raise StagingStop("STREAM_INVALID")
        return events

    def finish(self):
        if self.buffer or self.lines:
            raise StagingStop("STREAM_INVALID")


@dataclass(frozen=True)
class Receipt:
    request_id: str
    timestamp_bucket: str
    case: str
    route: str
    provider: str
    model: str
    stream: bool
    strategy: str
    reason_code: str
    original_input_tokens_estimate: int
    tokenizer_exact: bool
    input_tokens: int | None
    cached_tokens: int | None
    completion_tokens: int | None
    provider_cost_usd: str | None
    planner_expected_cost_usd: str
    provider_cost_prediction_error_usd: str | None
    input_token_prediction_error: int | None
    optimization_cost_usd: str
    optimization_latency_ms: float | None
    time_to_first_token_ms: float | None
    total_latency_ms: float
    evaluator_result: str
    fallback_action: str
    cache_impact: str
    http_status: int | None
    error: str


def metadata(record):
    """Closed schema: no arbitrary dictionaries, labels, diagnostics or bodies."""
    if type(record) is not Receipt:
        raise StagingStop("HARNESS_FAILED")
    data = asdict(record)
    try:
        UUID(record.request_id)
        datetime.strptime(record.timestamp_bucket, "%Y-%m-%dT%H:%M:00Z")
        assert record.case in {c.code for c in CORPUS} | {"K", "L", "Z"}
        assert record.route in {"DIRECT", "SIRIUSX"} and record.provider == "INCEPTION" and record.model == MODEL
        assert record.strategy in {"DIRECT", "NO_OP"}
        assert record.reason_code in {"DIRECT_BASELINE", "NO_MEANINGFUL_SAVING"}
        assert record.evaluator_result in {"PASS", "FAIL", "UNKNOWN"}
        assert record.fallback_action == "NONE" and record.cache_impact in {"PRESERVED", "UNKNOWN"}
        assert record.error in ERRORS and record.tokenizer_exact is False
        assert type(record.stream) is bool
        assert type(record.original_input_tokens_estimate) is int and record.original_input_tokens_estimate >= 0
        for key in ("input_tokens", "cached_tokens", "completion_tokens", "http_status"):
            value = data[key]
            assert value is None or type(value) is int and 0 <= value <= 10_000_000
        for key in ("provider_cost_usd", "optimization_cost_usd", "planner_expected_cost_usd"):
            value = data[key]
            assert value is None or type(value) is str and Decimal(value).is_finite() and 0 <= Decimal(value) <= 1
        value = record.provider_cost_prediction_error_usd
        assert value is None or type(value) is str and Decimal(value).is_finite() and abs(Decimal(value)) <= 1
        value = record.input_token_prediction_error
        assert value is None or type(value) is int and abs(value) <= 10_000_000
        for key in ("optimization_latency_ms", "time_to_first_token_ms", "total_latency_ms"):
            value = data[key]
            assert value is None or type(value) in (int, float) and Decimal(str(value)).is_finite() and 0 <= value <= 3_600_000
    except Exception:
        raise StagingStop("HARNESS_FAILED") from None
    return data


def timestamp_bucket():
    now = datetime.now(timezone.utc)
    return now.replace(minute=now.minute // 5 * 5, second=0, microsecond=0).strftime("%Y-%m-%dT%H:%M:00Z")


def verify_release():
    release = ROOT.parent / "releases/v0.1.0-rc.1"
    source = ROOT.parent / "siriusx"
    try:
        identity = json.loads((release / "RELEASE_IDENTITY.json").read_text())
        assert identity["container_image_digest"] == IMAGE_ID
        for name, digest in identity["files_sha256"].items():
            for parent in (release, source):
                with (parent / name).open("rb") as file:
                    assert hashlib.file_digest(file, "sha256").hexdigest() == digest
    except Exception:
        raise StagingStop("HARNESS_FAILED") from None


def inherited_budget():
    """Preserve prior attempts/reservations when switching staging providers."""
    try:
        snapshot = json.loads((ROOT / "prior-budget.json").read_text())
        current = json.loads((ROOT.parent / "staging-rc1/run/spend-ledger.json").read_text())
        assert set(snapshot) == {"provider", "model", "attempts", "charged_or_reserved_usd"}
        assert set(current) == {"model", "attempts", "charged_or_reserved_usd"}
        assert snapshot["provider"] == "OPENAI" and snapshot["model"] == "gpt-4.1-mini-2025-04-14"
        assert all(current[k] == snapshot[k] for k in current)
        assert type(snapshot["attempts"]) is int and 0 <= snapshot["attempts"] <= 100
        charged = Decimal(snapshot["charged_or_reserved_usd"])
        assert charged.is_finite() and 0 <= charged <= 1
        return snapshot["attempts"], charged
    except Exception:
        raise StagingStop("CAP_REACHED") from None


def initialize_ledger(config, output):
    attempts, charged = inherited_budget()
    ledger = SpendLedger(config, output / "spend-ledger.json")
    if not ledger.path.exists():
        ledger.attempts, ledger.charged = attempts, charged
        ledger._save()
    elif ledger.attempts < attempts or ledger.charged < charged:
        raise StagingStop("CAP_REACHED")
    return ledger


def request(client, config, ledger, case, key, route, *, stream=False, output=ROOT / "run"):
    payload = case.payload(MODEL, stream=stream)
    reserve = ledger.reserve(payload)  # Persist before any provider attempt.
    endpoint = PROVIDER_ENDPOINT if route == "DIRECT" else GATEWAY_ENDPOINT
    start = perf_counter()
    ttft, usage, status, cost, quality = None, None, None, None, "UNKNOWN"
    error, text, tool_calls = "NONE", "", []
    response = None
    try:
        with client.stream("POST", endpoint, json=payload,
                           headers={"authorization": "Bearer " + key, "accept-encoding": "identity"}) as response:
            status = response.status_code
            if status != 200:
                raise StagingStop("HTTP_ERROR")  # Do not consume or retain error body.
            if stream:
                buffer = SSEBuffer()
                done = False
                for chunk in response.iter_bytes():
                    for event in buffer.feed(chunk):
                        if done:
                            raise StagingStop("STREAM_INVALID")
                        if event == "[DONE]":
                            done = True
                            continue
                        data = json.loads(event)
                        if data.get("model") != MODEL:
                            raise StagingStop("USAGE_INVALID")
                        if data.get("usage") is not None:
                            if usage is not None:
                                raise StagingStop("USAGE_INVALID")
                            usage = checked_usage(data)
                        choices = data.get("choices", [])
                        if len(choices) > 1:
                            raise StagingStop("STREAM_INVALID")
                        for choice in choices:
                            delta = choice.get("delta", {})
                            if delta.get("content") or delta.get("tool_calls"):
                                if ttft is None:
                                    ttft = (perf_counter() - start) * 1000
                            text += delta.get("content") or ""
                            for part in delta.get("tool_calls", []):
                                index = part["index"]
                                if type(index) is not int or not 0 <= index <= 3:
                                    raise StagingStop("STREAM_INVALID")
                                while len(tool_calls) <= index:
                                    tool_calls.append({"function": {"name": "", "arguments": ""}})
                                for field in ("name", "arguments"):
                                    tool_calls[index]["function"][field] += part.get("function", {}).get(field, "")
                buffer.finish()
                if not done:
                    raise StagingStop("STREAM_INVALID")
            else:
                body = bytearray()
                for chunk in response.iter_bytes():
                    body.extend(chunk)
                    if len(body) > 1_048_576:
                        raise StagingStop("USAGE_INVALID")
                data = json.loads(body)
                if data.get("model") != MODEL:
                    raise StagingStop("USAGE_INVALID")
                usage = checked_usage(data)
                assert len(data["choices"]) == 1
                message = data["choices"][0]["message"]
                text = message.get("content") or ""
                tool_calls = message.get("tool_calls", [])
            if usage is None:
                raise StagingStop("USAGE_INVALID")
            cost = provider_cost(config, *usage)
            ledger.settle(reserve, cost)
            if usage[0] > config["maximum_context_tokens"] or usage[2] > config["maximum_completion_tokens"]:
                raise StagingStop("CAP_REACHED")
            quality = "PASS" if evaluate(case, text, tool_calls) else "FAIL"
            if quality != "PASS":
                raise StagingStop("QUALITY_FAIL")
    except StagingStop as exc:
        error = str(exc)
    except httpx.TimeoutException:
        error = "TIMEOUT"
    except httpx.HTTPError:
        error = "NETWORK_ERROR"
    except Exception:
        error = "STREAM_INVALID" if stream else "USAGE_INVALID"
    finally:
        if response is not None:
            response.request.headers.pop("authorization", None)
        # No exception repr, traceback, provider message, generated ID or body
        # enters any record. Discard active-call response material.
        text, tool_calls, response, payload = None, None, None, None
        client.cookies.clear()
    # The input estimate reproduces RC1's ephemeral analyzer, in a separate
    # package import; it returns derived metadata only. No raw values retained.
    from siriusx_optimizer.structure import inspect_structure, StructureConfig
    from siriusx_optimizer.tokenization import HeuristicTokenCounter
    estimate = inspect_structure(case.payload(MODEL, stream=stream), HeuristicTokenCounter(), StructureConfig()).input_tokens
    # Exact shipped CLI defaults: output estimate 512 and cache probability 0.
    # Keep this honest rather than substitute a better harness prediction.
    prediction = provider_cost(config, estimate, 0, 512)
    record = Receipt(str(uuid4()), timestamp_bucket(), case.code, route, "INCEPTION", MODEL, stream,
        "DIRECT" if route == "DIRECT" else "NO_OP", "DIRECT_BASELINE" if route == "DIRECT" else "NO_MEANINGFUL_SAVING",
        estimate, False, usage[0] if usage else None, usage[1] if usage else None, usage[2] if usage else None,
        str(cost) if cost is not None else None, str(prediction), str(prediction - cost) if cost is not None else None,
        estimate - usage[0] if usage else None, "0", None, ttft, (perf_counter() - start) * 1000,
        quality, "NONE", "PRESERVED" if route == "SIRIUSX" else "UNKNOWN", status, error)
    output.mkdir(parents=True, exist_ok=True)
    with (output / "requests.jsonl").open("a", encoding="utf-8") as file:
        file.write(json.dumps(metadata(record), ensure_ascii=False, allow_nan=False) + "\n")
    if error != "NONE":
        raise StagingStop(error) from None
    return record


def p95(values):
    if not values:
        return None
    return sorted(values)[max(0, (95 * len(values) + 99) // 100 - 1)]


def summary(records, phase, stop_reason):
    safe = [metadata(r) for r in records]
    direct = [r for r in records if r.route == "DIRECT"]
    proxy = [r for r in records if r.route == "SIRIUSX"]
    pairs = [(d, s) for d in direct for s in proxy if (d.case, d.stream) == (s.case, s.stream) and d.case not in {"K", "L"}]
    deltas = [s.total_latency_ms - d.total_latency_ms for d, s in pairs]
    # Cache differences are observations, not attributable optimization savings.
    paired_savings = sum((Decimal(d.provider_cost_usd) - Decimal(s.provider_cost_usd)
                         for d, s in pairs if d.provider_cost_usd is not None and s.provider_cost_usd is not None), Decimal(0))
    return dict(gate="NOT_PASSED", phase=phase, stop_reason=stop_reason, real_provider_requests=len(records),
        provider="INCEPTION", model=MODEL, direct_baseline_cost_usd=str(sum((Decimal(r.provider_cost_usd or "0") for r in direct), Decimal(0))),
        siriusx_provider_cost_usd=str(sum((Decimal(r.provider_cost_usd or "0") for r in proxy), Decimal(0))),
        optimization_cost_usd="0", measured_optimization_latency_ms=None,
        paired_observed_cost_difference_usd=str(paired_savings), attributable_optimizer_net_saving_usd="0",
        # NO_OP preserves the request. Reported provider-count differences
        # are observations and must not be attributed as tokens avoided.
        input_tokens_avoided=0,
        mean_latency_delta_ms=statistics.mean(deltas) if deltas else None, p95_latency_delta_ms=p95(deltas),
        direct_cache_hits=sum(r.cached_tokens is not None and r.cached_tokens > 0 for r in direct),
        siriusx_cache_hits=sum(r.cached_tokens is not None and r.cached_tokens > 0 for r in proxy),
        quality_failures=sum(r.evaluator_result == "FAIL" for r in records), fallback_count=0,
        errors=sum(r.error != "NONE" for r in records), privacy_violations_observed=0,
        tool_streaming_failures=sum(r.error != "NONE" and (r.stream or r.case.startswith("E")) for r in records),
        billing_basis="Provider-reported usage multiplied by configurable standard-text rates; input counts vary for identical requests; billing reconciliation remains unverified; not a provider invoice",
        optimization_cost_basis="No compressor, no model routing, no configured infrastructure/latency price; dollar overhead zero is unpriced, not proof of no infrastructure cost",
        requests=safe)


def verify_gateway(client):
    ready = client.get("http://127.0.0.1:8183/health/ready")
    version = client.get("http://127.0.0.1:8183/version")
    if ready.status_code != 200 or version.status_code != 200 or version.json().get("version") != "0.1.0-rc.1":
        raise StagingStop("HARNESS_FAILED")


def observation_admission(config, ledger):
    reserve = provider_cost(config, config["maximum_context_tokens"], 0, 128)
    if (ledger.attempts + 36 > config["maximum_requests"] or
            ledger.charged + 36 * reserve > Decimal(config["total_spend_ceiling_usd"]) or
            reserve > Decimal(config["per_request_spend_ceiling_usd"])):
        raise StagingStop("CAP_REACHED")
    return 36 * reserve


def compare_input_usage(direct, proxied, *, collect_calibration):
    metadata(direct)
    metadata(proxied)
    if direct.input_tokens != proxied.input_tokens:
        if not collect_calibration:
            raise StagingStop("PARITY_FAIL")
        print(json.dumps({"observation": "PROVIDER_REPORTED_INPUT_VARIATION", "case": direct.case,
                          "direct_input": direct.input_tokens, "gateway_input": proxied.input_tokens,
                          "economic_calibration": "UNVERIFIED"}), flush=True)


def run(key, *, output=ROOT / "run", collect_calibration=False):
    logging.disable(logging.CRITICAL)
    verify_release()
    config = load_config()
    output.mkdir(parents=True, exist_ok=True)
    ledger = initialize_ledger(config, output)
    if collect_calibration:
        observation_admission(config, ledger)
        print("CALIBRATION_COLLECTION_ONLY: No parity/economic gate is cleared; optimization remains disabled.", flush=True)
    records = []
    previous_lines = len((output / "requests.jsonl").read_text(encoding="utf-8").splitlines()) if (output / "requests.jsonl").exists() else 0
    phase, reason = "NO_OP_PARITY", "NONE"
    last_dispatch = None
    reference_body, byte_checks = None, []
    def check_outgoing_body(request):
        if request.method == "POST":
            matches = str(request.url) in {PROVIDER_ENDPOINT, GATEWAY_ENDPOINT} and request.content == reference_body
            byte_checks.append(matches)
            if not matches:
                raise StagingStop("PARITY_FAIL")
    with httpx.Client(timeout=config["provider_timeout_seconds"], trust_env=False, follow_redirects=False) as client:
        client.headers["accept"] = "application/json"
        client.event_hooks["request"].append(check_outgoing_body)
        verify_gateway(client)
        try:
            def send(case, route, stream=False):
                nonlocal last_dispatch, reference_body
                if last_dispatch is not None:
                    sleep(max(0, config["minimum_request_interval_seconds"] - (perf_counter() - last_dispatch)))
                inherited_budget()  # A changed old profile stops this run.
                last_dispatch = perf_counter()
                reference_body = client.build_request("POST", PROVIDER_ENDPOINT, json=case.payload(MODEL, stream=stream)).content
                prior_checks = len(byte_checks)
                try:
                    result = request(client, config, ledger, case, key, route, stream=stream, output=output)
                finally:
                    reference_body = None
                if len(byte_checks) != prior_checks + 1 or not byte_checks[-1]:
                    raise StagingStop("PARITY_FAIL")
                records.append(result)
                print(json.dumps({"case": case.code, "route": route, "stream": stream,
                                  "result": result.evaluator_result, "attempts": ledger.attempts}), flush=True)
                return result
            baseline = {case.code: send(case, "DIRECT") for case in CORPUS}
            for case in CORPUS:
                proxied = send(case, "SIRIUSX")
                compare_input_usage(baseline[case.code], proxied, collect_calibration=collect_calibration)
            for case in (CORPUS[0], CORPUS[4], CORPUS[6], CORPUS[7]):
                direct = send(case, "DIRECT", True)
                proxied = send(case, "SIRIUSX", True)
                compare_input_usage(direct, proxied, collect_calibration=collect_calibration)
            phase = "CACHE_MEASUREMENT"
            trial = uuid4().hex  # Synthetic trial label; not a content fingerprint.
            for route, code, label in (("DIRECT", "K", "direct"), ("SIRIUSX", "L", "sirius")):
                case = Case(code, ({"role": "system", "content": f"Synthetic trial {trial} {label}.\n" + CORPUS[1].messages[0]["content"]}, CORPUS[1].messages[1]), "READY")
                for _ in range(3):
                    send(case, route, True)
            # Shipped RC1 has no candidate producer or provider-native RAG
            # serializer in its CLI. Do not silently alter it to enable dedupe.
            phase, reason = "OPTIMIZATION_PHASE_BLOCKED", "RC1_DEDUPE_ADAPTER_NOT_CONFIGURED"
            # BENIGN_REAL is intentionally gated behind all required phases.
            # No phase can produce CONTROLLED STAGING GATE: PASSED here.
        except StagingStop as exc:
            reason = str(exc)
        except Exception:
            reason = "HARNESS_FAILED"
        finally:
            key, reference_body = None, None
    # Include failed receipts written before request() raises. Closed schema
    # validation rejects any tampered/nested content before dashboard/reporting.
    lines = (output / "requests.jsonl").read_text(encoding="utf-8").splitlines() if (output / "requests.jsonl").exists() else []
    records = [Receipt(**json.loads(line)) for line in lines[previous_lines:]]
    result = summary(records, phase, reason)
    status = {"collection_only": collect_calibration, "gate": "NOT_PASSED",
              "economic_calibration": "UNVERIFIED", "optimization_enabled": False,
              "outgoing_body_checks": len(byte_checks), "outgoing_body_checks_passed": sum(byte_checks),
              "requests_in_this_run": len(records), "phase": phase, "stop_reason": reason,
              "billing_basis": "Usage from provider responses at configured rates; account/invoice reconciliation unverified"}
    (output / "calibration-status.json").write_text(json.dumps(status, indent=2) + "\n", encoding="utf-8")
    (output / "metrics.json").write_text(json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    write_report(result, ledger)
    print(json.dumps({"gate": "NOT_PASSED", "phase": phase, "stop_reason": reason,
                      "attempts": ledger.attempts, "charged_or_reserved_usd": str(ledger.charged),
                      "collection_only": collect_calibration, "economic_calibration": "UNVERIFIED"}))
    return 2


def write_report(result, ledger):
    """Metadata-only generated report. The full gate stays blocked explicitly."""
    table = [
        ("Provider tested", result["provider"]), ("Model tested", result["model"]),
        ("Number of real provider requests in this run", result["real_provider_requests"]),
        ("Cumulative provider attempts against cap", ledger.attempts),
        ("Charged or reserved USD across runs", ledger.charged),
        ("Direct baseline cost USD", result["direct_baseline_cost_usd"]),
        ("SiriusX provider cost USD", result["siriusx_provider_cost_usd"]),
        ("Paired observed cost difference USD", result["paired_observed_cost_difference_usd"]),
        ("Gross attributable optimizer savings USD", "0 (NO_OP only)"),
        ("Compressor/model routing cost USD", "0 (disabled)"),
        ("Infrastructure and dollar latency overhead", "Unpriced; no all-in net value claim"),
        ("Attributable optimizer net savings USD", "0 before unpriced overhead"),
        ("Token reduction", result["input_tokens_avoided"]),
        ("Direct cache-hit requests", result["direct_cache_hits"]),
        ("SiriusX cache-hit requests", result["siriusx_cache_hits"]),
        ("Mean latency delta ms", result["mean_latency_delta_ms"]),
        ("P95 latency delta ms (nearest rank)", result["p95_latency_delta_ms"]),
        ("Quality regressions", result["quality_failures"]),
        ("Fallback count", "0; NO_OP path has no optimizer/evaluator callbacks"),
        ("Errors", result["errors"]), ("Privacy violations observed", result["privacy_violations_observed"]),
        ("Tool/streaming failures", result["tool_streaming_failures"])]
    text = "# STAGING_REPORT_RC1\n\nCONTROLLED STAGING GATE: NOT PASSED\n\n"
    text += "Phase: " + result["phase"] + ". Stop reason: " + result["stop_reason"] + ".\n\n"
    text += "Economic calibration: UNVERIFIED. Provider input counts varied for identical direct requests. Request-body integrity and response-quality checks remain hard stops. Calibration-only collection may record differing usage counts without clearing any gate. See run/calibration-status.json for this run's collection mode and body-check counts.\n\n"
    text += "| Measurement | Result |\n|---|---|\n" + "\n".join(f"| {name} | {value if value is not None else 'Unavailable'} |" for name, value in table) + "\n\n"
    text += "Costs use observed provider usage and configurable rates, not an invoice. Direct-first execution warms the provider cache; observed price differences do not prove optimizer savings. Cache experiments use separate synthetic prefixes. TTFT is measured only for streamed content/tool deltas; nonstream TTFT is unavailable. Prediction errors are in metadata receipts and reflect the frozen CLI's heuristic tokenizer, cache probability 0, and 512-token output estimate.\n\n"
    text += "RC1 remains immutable. It has no candidate producer or Inception RAG serializer in its shipped launcher; its bundled dashboard is mock data. Real dedupe, cache-hit probability calibration, exact optimization overhead observation, and the final benign request remain gated. Any application remedy must be separately versioned 0.1.0-rc.2. This report does not declare RC1 publicly production-ready.\n\n"
    text += "Only derived records are retained. Raw requests/responses and Authorization headers are not written. Synthetic corpus is separate. External staging dashboard reads validated metadata only. Gateway logs are disabled. Inception has no documented store flag here; provider-side retention must be checked separately. Only synthetic data is sent.\n"
    text += "\nPreparation/regression evidence remains in PREPARATION_VERIFICATION.json, REGRESSION_RESULTS.json and LOCAL_DEPLOYMENT_PROBES.json. Quality PASS/WARN/FAIL here describes deterministic corpus output checks; the NO_OP path skips a representation transformation evaluator.\n"
    (ROOT / "STAGING_REPORT_RC1.md").write_text(text, encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description="Controlled RC1 NO_OP/cache staging; no keys in arguments or files")
    parser.add_argument("--check", action="store_true", help="Verify artifacts/config/corpus without network or credentials")
    parser.add_argument("--collect-calibration", action="store_true", help="Collect NO_OP/stream/cache observations without clearing accounting or optimization gates")
    args = parser.parse_args()
    logging.disable(logging.CRITICAL)
    key = None
    lock = ROOT / "run.lock"
    acquired = False
    try:
        verify_release()
        config = load_config()
        for case in CORPUS:
            size = len(json.dumps(case.payload(MODEL), ensure_ascii=False).encode("utf-8"))
            if size > config["maximum_request_bytes"] or size + 4096 > config["maximum_context_tokens"]:
                raise StagingStop("CAP_REACHED")
        if args.check:
            maximum = None
            if args.collect_calibration:
                inherited_budget()
                ledger = SpendLedger(config, ROOT / "run/spend-ledger.json")
                maximum = str(observation_admission(config, ledger))
            print(json.dumps({"artifact_integrity": "PASSED", "configuration": "PASSED", "synthetic_cases": len(CORPUS), "real_requests": 0,
                              "collection_only": args.collect_calibration, "maximum_new_reserved_usd": maximum}))
            return 0
        if not sys.stdin.isatty():
            print("STAGING_KEY_REQUIRED: Run interactively. Never pass a key in arguments, files or chat.")
            return 2
        if (ROOT.parent / "staging-rc1/run.lock").exists():
            print("OTHER_STAGING_RUN_ACTIVE: Close the OpenAI staging runner before using Inception.")
            return 2
        fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        os.close(fd)
        acquired = True
        # getpass never echoes into shell history, logs, Docker config or env.
        key = getpass.getpass("Dedicated Inception staging key (hidden; no production key): ")
        if not key or not key.isascii() or any(c.isspace() for c in key):
            raise StagingStop("HARNESS_FAILED")
        return run(key, collect_calibration=args.collect_calibration)
    except KeyboardInterrupt:
        print("STAGING_INTERRUPTED: Reservations retained. No request is retried.")
        return 2
    except Exception:
        print("STAGING_STOPPED: Configuration, credentials, integrity or admission unavailable.")
        return 2
    finally:
        key = None
        if acquired:
            lock.unlink(missing_ok=True)


if __name__ == "__main__":
    raise SystemExit(main())
