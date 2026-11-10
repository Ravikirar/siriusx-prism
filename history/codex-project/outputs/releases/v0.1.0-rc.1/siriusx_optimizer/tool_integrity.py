"""Ephemeral, linear tool-chain validation. No reconstruction or raw diagnostics."""
from dataclasses import dataclass
from collections import deque
from .contracts import Contract
from .enums import QualityStatus
from .evaluation import CheckCode, EvaluationResult, SemanticCheck, SemanticSummary


@dataclass(frozen=True, slots=True, kw_only=True)
class ToolProtocol:
    # Chat-completions requires uninterrupted result messages after a call group.
    # Other explicitly configured compatible protocols may allow intervening turns.
    require_adjacent_results: bool = True
    results_in_call_order: bool = False
    arguments_are_objects: bool = False

    def __post_init__(self):
        if any(type(value) is not bool for value in (self.require_adjacent_results, self.results_in_call_order, self.arguments_are_objects)):
            raise ValueError("Typed tool protocol required")


@dataclass(frozen=True, slots=True, kw_only=True)
class ToolChainResult(Contract):
    valid: bool
    call_count: int
    result_count: int


def _validate(messages, protocol):
    if type(messages) is not list:
        raise ValueError("Invalid tool structure")
    issued, completed, pending = set(), set(), {}
    ordered = deque()
    for message in messages:
        if type(message) is not dict:
            raise ValueError("Invalid tool structure")
        role = message.get("role")
        if pending and protocol.require_adjacent_results and role != "tool":
            raise ValueError("Invalid tool structure")
        if "tool_calls" in message:
            calls = message["tool_calls"]
            if role != "assistant" or type(calls) is not list or not calls or pending:
                raise ValueError("Invalid tool structure")
            for call in calls:
                if type(call) is not dict or call.get("type") != "function":
                    raise ValueError("Invalid tool structure")
                identity, function = call.get("id"), call.get("function")
                if type(identity) is not str or not identity or len(identity) > 256 or identity in issued:
                    raise ValueError("Invalid tool structure")
                if type(function) is not dict or type(function.get("name")) is not str or not function["name"] or len(function["name"]) > 128:
                    raise ValueError("Invalid tool structure")
                arguments = function.get("arguments")
                if type(arguments) is not (dict if protocol.arguments_are_objects else str):
                    raise ValueError("Invalid tool structure")
                issued.add(identity); pending[identity] = None
                if protocol.results_in_call_order:
                    ordered.append(identity)
        if role == "tool":
            identity = message.get("tool_call_id")
            if type(identity) is not str or identity not in pending or identity in completed:
                raise ValueError("Invalid tool structure")
            if protocol.results_in_call_order:
                if identity != ordered.popleft():
                    raise ValueError("Invalid tool structure")
            if type(message.get("content")) not in (str, list):
                raise ValueError("Invalid tool structure")
            completed.add(identity); pending.pop(identity)
        elif "tool_call_id" in message:
            raise ValueError("Invalid tool structure")
    if pending:
        raise ValueError("Invalid tool structure")
    return len(issued), len(completed)


def validate_tool_chains(request: dict, protocol: ToolProtocol = ToolProtocol()) -> ToolChainResult:
    """Each array is its own dependency scope; IDs must be unique and resolved.

    Streaming output is intentionally not parsed here. These are completed
    incoming history messages, never partial downstream SSE delta fragments.
    """
    try:
        if type(request) is not dict or type(protocol) is not ToolProtocol:
            raise ValueError("Invalid tool structure")
        protocol.__post_init__()
        tools = request.get("tools", [])
        if type(tools) is not list:
            raise ValueError("Invalid tool structure")
        for tool in tools:
            if type(tool) is not dict or tool.get("type") != "function" or type(tool.get("function")) is not dict:
                raise ValueError("Invalid tool structure")
            function = tool["function"]
            if type(function.get("name")) is not str or not function["name"] or len(function["name"]) > 128:
                raise ValueError("Invalid tool structure")
            if "parameters" in function and type(function["parameters"]) is not dict:
                raise ValueError("Invalid tool structure")
        calls = results = 0
        for messages in (request.get("few_shot_examples", []), request["messages"]):
            count, completed = _validate(messages, protocol)
            calls += count; results += completed
        return ToolChainResult(valid=True, call_count=calls, result_count=results)
    except Exception:
        return ToolChainResult(valid=False, call_count=0, result_count=0)


def tool_chain_failure() -> EvaluationResult:
    return EvaluationResult(status=QualityStatus.FAIL, confidence=1, failed_checks=(CheckCode.STRUCTURE,),
        protected_anchor_integrity=QualityStatus.PASS, constraint_integrity=QualityStatus.PASS,
        numerical_integrity=QualityStatus.PASS, structured_output_integrity=QualityStatus.FAIL,
        provenance_integrity=QualityStatus.PASS, semantic_check=SemanticCheck(status=QualityStatus.UNKNOWN,
            confidence=None, summary=SemanticSummary.NOT_RUN), evaluator_latency_ms=0)


def validate_tool_transform(original, transformed, protocol=ToolProtocol()):
    """A multi-call assistant turn and its results form one atomic unit.

    Entire units may be removed. Retained calls and results must be unchanged;
    syntactically valid renaming, partial removal, or result mutation is unsafe.
    All indexes are ephemeral and scoped to this call.
    """
    if not validate_tool_chains(original, protocol).valid or not validate_tool_chains(transformed, protocol).valid:
        return False
    for scope in ("messages", "few_shot_examples"):
        before, after = original.get(scope, []), transformed.get(scope, [])
        retained = {call["id"]: message for message in after for call in message.get("tool_calls", [])}
        results = {message["tool_call_id"]: message for message in after if message.get("role") == "tool"}
        original_results = {message["tool_call_id"]: message for message in before if message.get("role") == "tool"}
        original_ids = set()
        for message in before:
            calls = message.get("tool_calls", [])
            identities = {call["id"] for call in calls}
            original_ids.update(identities)
            if identities & retained.keys():
                if not identities <= retained.keys():
                    return False
                group = retained[next(iter(identities))]
                if group != message or any(retained[key] is not group or results[key] != original_results[key] for key in identities):
                    return False
        if retained.keys() - original_ids:
            return False
    return True
