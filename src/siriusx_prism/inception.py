"""Inception (Mercury) chat completions, pass-through only. Strict response
normalization derived from the Beta.8 validator: only assistant text leaves."""
import math
import re
from dataclasses import dataclass

from . import http
from .errors import Code, PrismError
from .models import ModelProfile

ENDPOINT = "https://api.inceptionlabs.ai/v1/chat/completions"


def outbound(request: dict, profile: ModelProfile) -> dict:
    messages = []
    if request.get("system"):
        messages.append({"role": "system", "content": request["system"]})
    text = request["prompt"]
    if request.get("documents"):
        text += "\n\nRetrieved evidence:\n" + "\n".join(
            f"Source {doc['source']}: {doc['content']}" for doc in request["documents"])
    messages.append({"role": "user", "content": text})
    return {"model": profile.model_id, "messages": messages,
            "max_completion_tokens": request["max_output_tokens"],
            "temperature": max(0.0, min(1.0, request["temperature"])), "stream": False}


def _bounded(value, depth=0, budget=None):
    budget = budget if budget is not None else [20000]
    budget[0] -= 1
    if depth > 24 or budget[0] < 0:
        raise PrismError(Code.RESPONSE_INVALID)
    if type(value) is dict:
        for item in value.values():
            _bounded(item, depth + 1, budget)
    elif type(value) is list:
        for item in value:
            _bounded(item, depth + 1, budget)
    elif type(value) is float and not math.isfinite(value):
        raise PrismError(Code.RESPONSE_INVALID)


@dataclass
class Usage:
    prompt: int
    output: int
    reasoning: int | None


def normalize(value: dict, profile: ModelProfile) -> tuple[str, Usage | None, bool]:
    _bounded(value)
    model = value.get("model")
    if type(model) is not str or not re.fullmatch(re.escape(profile.model_id) + r"(?:-[0-9a-z.-]{1,40})?", model):
        raise PrismError(Code.RESPONSE_INVALID)
    choices = value.get("choices")
    if type(choices) is not list or len(choices) != 1 or type(choices[0]) is not dict:
        raise PrismError(Code.RESPONSE_INVALID)
    choice = choices[0]
    if choice.get("index", 0) != 0:
        raise PrismError(Code.RESPONSE_INVALID)
    message = choice.get("message")
    if type(message) is not dict or message.get("role") != "assistant":
        raise PrismError(Code.RESPONSE_INVALID)
    if message.get("tool_calls") or message.get("function_call") is not None:
        raise PrismError(Code.RESPONSE_INVALID)
    finish = choice.get("finish_reason")
    if finish == "content_filter" or message.get("refusal"):
        raise PrismError(Code.RESPONSE_BLOCKED)
    if finish not in ("stop", "length"):
        raise PrismError(Code.RESPONSE_INVALID)
    content = message.get("content")
    if type(content) is not str or (not content and finish == "stop"):
        raise PrismError(Code.RESPONSE_INVALID)
    usage = value.get("usage")
    parsed = None
    if usage is not None:
        try:
            prompt, output, total = (usage[k] for k in ("prompt_tokens", "completion_tokens", "total_tokens"))
            if any(type(x) is not int or not 0 <= x <= 100_000_000 for x in (prompt, output, total)):
                raise ValueError
            if prompt + output != total:
                raise ValueError
            details = usage.get("completion_tokens_details") or {}
            reasoning = details.get("reasoning_tokens") if type(details) is dict else None
            if reasoning is not None and (type(reasoning) is not int or reasoning < 0):
                raise ValueError
            parsed = Usage(prompt, output, reasoning)
        except Exception:  # noqa: BLE001
            raise PrismError(Code.RESPONSE_INVALID) from None
    return content, parsed, finish == "length"


class InceptionClient:
    def __init__(self, session):
        self.session = session

    def generate(self, body: dict, profile: ModelProfile, key: str, *, cancelled=None):
        value, _ = http.post_json(self.session, ENDPOINT, body, {"authorization": "Bearer " + key},
                                  cancelled=cancelled)
        return normalize(value, profile)
