"""Synthetic public test content. Never load customer data into this corpus."""
from dataclasses import dataclass
import json


@dataclass(frozen=True)
class Case:
    code: str
    messages: tuple[dict, ...]
    expected: str | None = None
    tools: tuple[dict, ...] = ()
    structured: bool = False
    force_tool: bool = False

    def payload(self, model, *, stream=False):
        data = dict(model=model, messages=list(self.messages), temperature=0.5,
                    max_completion_tokens=128, reasoning_effort="instant", diffusing=False, stream=stream)
        if self.tools:
            data["tools"] = list(self.tools)
        if self.force_tool:
            data["tool_choice"] = {"type": "function", "function": {"name": "synthetic_lookup"}}
        if self.structured:
            data["response_format"] = {"type": "json_schema", "json_schema": {
                "name": "synthetic_answer", "strict": True, "schema": {
                    "type": "object", "properties": {"amount": {"type": "integer", "enum": [50]}},
                    "required": ["amount"], "additionalProperties": False}}}
        if stream:
            data["stream_options"] = {"include_usage": True}
        return json.loads(json.dumps(data, ensure_ascii=False))


LOOKUP = {"type": "function", "function": {"name": "synthetic_lookup",
    "description": "Return an explicitly synthetic inventory quantity.", "strict": True,
    "parameters": {"type": "object", "properties": {"amount": {"type": "integer", "enum": [50]}},
                   "required": ["amount"], "additionalProperties": False}}}
PREFIX = "Synthetic reference material. Each line is an independent fictional inventory entry.\n" + "\n".join(
    f"Item {i:03d}: blue box, quantity 50, never exceed 50."
    for i in range(110)) + "\nAlways answer the user with exactly READY."
RAG = "Synthetic evidence: Atlas warehouse has 50 blue boxes. Never claim 500. Shipping version 2.1 is required."
CORPUS = (
    Case("A", ({"role": "user", "content": "What is 2 plus 2? Reply with exactly 4."},), "4"),
    Case("B", ({"role": "system", "content": PREFIX}, {"role": "user", "content": "Confirm readiness."}), "READY"),
    Case("C", ({"role": "system", "content": "Use the evidence. Return only the number of blue boxes."},
               {"role": "user", "content": "\n\n".join([RAG] * 5) + "\nHow many blue boxes?"}), "50"),
    Case("D", tuple([{"role": "system", "content": "The final inventory quantity is 50. Return only 50 when asked."}] +
         [m for i in range(24) for m in ({"role": "user", "content": f"Fictional branch {i}: remember quantity 50."},
                                       {"role": "assistant", "content": "Understood: 50."})] +
         [{"role": "user", "content": "What is the final quantity?"}]), "50"),
    Case("E", ({"role": "user", "content": "Call synthetic_lookup with amount 50."},), tools=(LOOKUP,), force_tool=True),
    Case("E2", ({"role": "user", "content": "Look up 50."},
                {"role": "assistant", "content": None, "tool_calls": [{"id": "call_synthetic_1", "type": "function",
                    "function": {"name": "synthetic_lookup", "arguments": '{"amount":50}'}}]},
                {"role": "tool", "tool_call_id": "call_synthetic_1", "content": '{"amount":50}'},
                {"role": "user", "content": "Return only the quantity from the tool result."}), "50", tools=(LOOKUP,)),
    Case("F", ({"role": "user", "content": "Return JSON with integer amount 50."},), structured=True),
    Case("G", ({"role": "user", "content": "केवल यह लिखें: नमस्ते 🌍"},), "नमस्ते 🌍"),
    Case("H", ({"role": "user", "content": "Compute this Python code without changing it: ```python\nx = 50\nprint(x // 10)\n```\nReply with only the printed number."},), "5"),
    Case("I", ({"role": "user", "content": "Synthetic limit is 50, not 500; discount 10%, date 2026-09-26, version 2.1. Return only the limit."},), "50"),
    Case("J", ({"role": "system", "content": "You must not include red. Only include blue; never green."},
               {"role": "user", "content": "Return the sole permitted color, one lowercase word."}), "blue"),
)
BENIGN_REAL = Case("Z", ({"role": "user", "content": "What is 2 plus 2? Reply with only the number."},), "4")


def evaluate(case, text, tool_calls):
    """Deterministic output checks; no embeddings or paid evaluator."""
    try:
        if case.force_tool:
            return len(tool_calls) == 1 and tool_calls[0]["function"]["name"] == "synthetic_lookup" and (
                json.loads(tool_calls[0]["function"]["arguments"]) == {"amount": 50})
        if case.structured:
            return json.loads(text) == {"amount": 50}
        return text.strip() == case.expected
    except Exception:
        return False
