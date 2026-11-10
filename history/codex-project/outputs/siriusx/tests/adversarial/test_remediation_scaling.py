from siriusx_optimizer.structure import inspect_structure
from siriusx_optimizer.tokenization import HeuristicTokenCounter
from siriusx_optimizer.context import build_context_plan
from siriusx_optimizer.tool_integrity import validate_tool_chains, validate_tool_transform, ToolProtocol
from copy import deepcopy


def test_large_unique_and_duplicate_retrieval_counts():
    originals = [{"content": "Synthetic unique evidence " + str(i)} for i in range(10000)]
    counter = HeuristicTokenCounter()
    result = inspect_structure({"messages": [], "retrieved_documents": originals + originals},counter)
    assert result.retrieved_document_count == 20000
    assert result.duplicate_tokens == sum(counter.count(document["content"]).estimated_token_count for document in originals)


def test_large_historical_claim_ledger_and_active_state():
    request = {"messages": [{"role":"user","content":"Draft a report."}] +
        [{"role":"assistant","content":f"Entity{i} is Value{i}."} for i in range(5000)] +
        [{"role":"user","content":"What about it?"}]}
    result = build_context_plan(request)
    assert len(result.provenance.entries) == 5000
    assert all(entry.fact.verification_status.value == "UNVERIFIED" for entry in result.provenance.entries)


def test_large_tool_graph_matching_is_complete():
    messages = []
    for index in range(5000):
        identity = f"call{index}"
        messages.extend([{"role":"assistant","content":None,"tool_calls":[{"id":identity,"type":"function",
            "function":{"name":"lookup","arguments":"{}"}}]}, {"role":"tool","tool_call_id":identity,"content":"Evidence."}])
    result = validate_tool_chains({"messages":messages})
    assert result.valid and result.call_count == result.result_count == 5000


def test_large_atomic_group_and_ordered_matching():
    calls = [{"id":f"call{i}","type":"function","function":{"name":"lookup","arguments":"{}"}} for i in range(5000)]
    request = {"messages":[{"role":"assistant","content":None,"tool_calls":calls}] +
        [{"role":"tool","tool_call_id":call["id"],"content":"Evidence."} for call in calls]}
    protocol = ToolProtocol(results_in_call_order=True)
    assert validate_tool_chains(request,protocol).valid
    assert validate_tool_transform(request,deepcopy(request),protocol)
