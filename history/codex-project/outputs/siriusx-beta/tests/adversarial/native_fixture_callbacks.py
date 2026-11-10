"""Importable worker callbacks used by native-compaction security tests."""


def orphan_tool_result(value):
    request = value["request"]
    # Test-only fault: drop one response from the tool-call graph. The gateway
    # must reject this optimized representation and apply route-gated fallback.
    del request["messages"][2]
    return {"request": request, "observation": {}}
