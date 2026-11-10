"""Additional regressions; original audit reproductions are untouched."""
from copy import deepcopy
import json
import pytest
from fastapi.testclient import TestClient
from siriusx_optimizer import PrivacyStatus
from siriusx_optimizer.plugins import PluginSpec, PluginType, PluginSupervisor
from siriusx_optimizer.plugins.adapters import IsolatedNativeAdapter
from siriusx_optimizer.gateway.security import SecurityPolicy
from siriusx_optimizer.strategies import NativeCompactionStrategy, ChunkPermissions
from siriusx_optimizer.tool_integrity import ToolProtocol, validate_tool_chains, validate_tool_transform
from .conftest import AUDIT_AUTH
from .test_known_blockers import ExplicitTestEvaluator


def history():
    return {"model": "MODEL", "messages": [
        {"role": "user", "content": "Look up evidence."},
        {"role": "assistant", "content": None, "tool_calls": [
            {"id": name, "type": "function", "function": {"name": "lookup", "arguments": "{}"}}
            for name in ("first", "second")]},
        {"role": "tool", "tool_call_id": "first", "content": "Evidence one."},
        {"role": "tool", "tool_call_id": "second", "content": "Evidence two."},
        {"role": "user", "content": "Write the report."}]}


@pytest.mark.parametrize("mutation", ["missing", "orphan", "duplicate", "unknown", "null", "scalar", "nested",
    "no_id", "numeric_id", "no_name", "bad_arguments", "wrong_role", "null_calls", "duplicate_call", "null_function"])
def test_reject_invalid_tool_graph(mutation):
    request = history(); messages = request["messages"]; call = messages[1]["tool_calls"][0]
    if mutation == "missing": messages.pop(2)
    elif mutation == "orphan": messages.pop(1)
    elif mutation == "duplicate": messages[3]["tool_call_id"] = "first"
    elif mutation == "unknown": messages[3]["tool_call_id"] = "unknown"
    elif mutation in {"null", "scalar", "nested"}: messages[1]["tool_calls"][0] = {"null": None, "scalar": 50, "nested": []}[mutation]
    elif mutation == "no_id": call.pop("id")
    elif mutation == "numeric_id": call["id"] = 42
    elif mutation == "no_name": call["function"].pop("name")
    elif mutation == "bad_arguments": call["function"]["arguments"] = {}
    elif mutation == "wrong_role": messages[1]["role"] = "user"
    elif mutation == "null_calls": messages[1]["tool_calls"] = None
    elif mutation == "duplicate_call": messages[1]["tool_calls"][1]["id"] = "first"
    elif mutation == "null_function": call["function"] = None
    assert not validate_tool_chains(request).valid


@pytest.mark.parametrize("ordered", [False, True])
def test_provider_result_order(ordered):
    request = history(); request["messages"][2:4] = reversed(request["messages"][2:4])
    assert validate_tool_chains(request, ToolProtocol(results_in_call_order=ordered)).valid is (not ordered)


def test_explicit_nonadjacent_and_object_argument_protocol():
    request = history(); request["messages"].insert(2, {"role": "user", "content": "Interleaved protocol turn."})
    for call in request["messages"][1]["tool_calls"]: call["function"]["arguments"] = {}
    assert not validate_tool_chains(request).valid
    assert validate_tool_chains(request, ToolProtocol(require_adjacent_results=False, arguments_are_objects=True)).valid


@pytest.mark.parametrize("mutation", ["drop_result", "drop_call", "partial_group", "rename", "change_result", "change_function"])
def test_atomic_group_transform(mutation):
    original = history(); candidate = deepcopy(original); messages = candidate["messages"]
    if mutation == "drop_result": messages.pop(2)
    elif mutation == "drop_call": messages.pop(1)
    elif mutation == "partial_group": messages[1]["tool_calls"].pop(); messages.pop(3)
    elif mutation == "rename": messages[1]["tool_calls"][0]["id"] = "new"; messages[2]["tool_call_id"] = "new"
    elif mutation == "change_result": messages[2]["content"] = "Different evidence."
    elif mutation == "change_function": messages[1]["tool_calls"][0]["function"]["name"] = "different"
    assert not validate_tool_transform(original, candidate)


def test_complete_atomic_removal_is_structurally_valid():
    original = history(); candidate = deepcopy(original); del candidate["messages"][1:4]
    assert validate_tool_transform(original, candidate)


@pytest.mark.parametrize("stream", [False, True])
def test_valid_completed_tool_history_passes_untouched(stream, adversarial_gateway):
    request = history(); request["stream"] = stream
    app, _, sent = adversarial_gateway()
    with TestClient(app) as client:
        response = client.post("/v1/chat/completions", headers={"authorization": AUDIT_AUTH}, json=request)
    assert response.status_code == 200 and json.loads(sent[0].content) == request


@pytest.mark.parametrize("permitted", [True, False])
def test_native_tool_failure_current_privacy_controls_fallback(permitted, adversarial_gateway):
    callback = PluginSpec(module="adversarial.native_fixture_callbacks", function="orphan_tool_result",
        plugin_type=PluginType.NATIVE_COMPACTOR)
    with PluginSupervisor() as supervisor:
        adapter = IsolatedNativeAdapter(supervisor, callback)
        route = SecurityPolicy(privacy_status=PrivacyStatus.ALLOWED,
            allowed_routes=frozenset({("AUDIT", "MODEL")}) if permitted else frozenset())
        app, _, sent = adversarial_gateway(security=route, candidates="callback_fixtures:native_candidates",
            executors=(NativeCompactionStrategy(adapter),), evaluator=ExplicitTestEvaluator(),
            permissions=ChunkPermissions())
        request = history()
        with TestClient(app) as client:
            response = client.post("/v1/chat/completions", headers={"authorization": AUDIT_AUTH}, json=request)
        assert response.status_code == (200 if permitted else 403)
        assert len(sent) == int(permitted)
        # A tool-call graph failure must never send the broken optimized form.
        if sent: assert json.loads(sent[0].content) == request
