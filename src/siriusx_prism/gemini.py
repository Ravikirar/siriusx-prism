"""Gemini Developer API: request mapping, native token counting and strict
response parsing. Derived from the qualified Beta.3/Stage 7 mapping, now
parameterized by model profile."""
import json
import re
from dataclasses import dataclass

from . import http
from .errors import Code, PrismError
from .models import ModelProfile

BASE = "https://generativelanguage.googleapis.com/v1beta/models/"
BLOCKED_FINISH = {"SAFETY", "RECITATION", "BLOCKLIST", "PROHIBITED_CONTENT", "SPII",
                  "IMAGE_SAFETY", "LANGUAGE"}


def native(request: dict, profile: ModelProfile) -> dict:
    """Deterministic mapping. NO_OP sends exactly this body."""
    prompt = request["prompt"]
    documents = request.get("documents", [])
    text = prompt
    if documents:
        text += "\n\nRetrieved evidence:\n" + "\n".join(
            f"Source {doc['source']}: {doc['content']}" for doc in documents)
    generation = {"temperature": request["temperature"], "candidateCount": 1,
                  "maxOutputTokens": request["max_output_tokens"]}
    if profile.thinking_level:
        generation["thinkingConfig"] = {"thinkingLevel": profile.thinking_level}
    result = {"contents": [{"role": "user", "parts": [{"text": text}]}], "generationConfig": generation}
    if profile.optimization_qualified:
        result["store"] = False  # Part of the exact qualified body shape.
    if request.get("system"):
        result["systemInstruction"] = {"parts": [{"text": request["system"]}]}
    return result


def encode(value) -> bytes:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode()


CACHE_REFERENCE_KEYS = {"cachedcontent", "cached_content", "previous_interaction_id",
                        "previousinteractionid", "session", "session_id", "thoughtsignature"}


def has_cache_reference(value) -> bool:
    """Explicit or stateful cache references anywhere make cache state UNKNOWN."""
    stack, nodes = [value], 0
    while stack:
        nodes += 1
        if nodes > 100_000:
            return True
        item = stack.pop()
        if isinstance(item, dict):
            if any(type(k) is not str or k.casefold() in CACHE_REFERENCE_KEYS for k in item):
                return True
            stack.extend(item.values())
        elif isinstance(item, list):
            stack.extend(item)
    return False


def _int(value, *, zero=True):
    if type(value) is not int or not (0 if zero else 1) <= value <= 100_000_000:
        raise PrismError(Code.RESPONSE_INVALID)
    return value


@dataclass
class Usage:
    prompt: int
    cached: int | None
    output: int
    thoughts: int | None
    total: int


def usage(value: dict, *, strict: bool) -> Usage:
    try:
        u = value["usageMetadata"]
        prompt = _int(u["promptTokenCount"], zero=False)
        output = _int(u.get("candidatesTokenCount", 0))
        total = _int(u["totalTokenCount"], zero=False)
        cached = _int(u["cachedContentTokenCount"]) if "cachedContentTokenCount" in u else None
        thoughts = _int(u["thoughtsTokenCount"]) if "thoughtsTokenCount" in u else None
        tool = _int(u.get("toolUsePromptTokenCount", 0))
    except PrismError:
        raise
    except Exception:  # noqa: BLE001
        raise PrismError(Code.RESPONSE_INVALID) from None
    if cached is not None and cached > prompt:
        raise PrismError(Code.RESPONSE_INVALID)
    if strict and (tool != 0 or total != prompt + output + (thoughts or 0)):
        raise PrismError(Code.ACCOUNTING)
    return Usage(prompt, cached, output, thoughts, total)


def candidate(value: dict, profile: ModelProfile) -> tuple[str, bool]:
    """Returns (visible text, truncated). Thought parts are never shown."""
    feedback = value.get("promptFeedback")
    if type(feedback) is dict and feedback.get("blockReason"):
        raise PrismError(Code.RESPONSE_BLOCKED)
    version = value.get("modelVersion")
    if type(version) is not str or not re.fullmatch(re.escape(profile.model_id) + r"(?:-[0-9a-z.-]{1,40})?",
                                                   version):
        raise PrismError(Code.RESPONSE_INVALID)
    candidates = value.get("candidates")
    if type(candidates) is not list or len(candidates) != 1 or type(candidates[0]) is not dict:
        raise PrismError(Code.RESPONSE_INVALID)
    item = candidates[0]
    finish = item.get("finishReason")
    if finish in BLOCKED_FINISH:
        raise PrismError(Code.RESPONSE_BLOCKED)
    if finish not in ("STOP", "MAX_TOKENS"):
        raise PrismError(Code.RESPONSE_INVALID)
    content = item.get("content", {})
    parts = content.get("parts", []) if type(content) is dict else None
    if type(parts) is not list or len(parts) > 512:
        raise PrismError(Code.RESPONSE_INVALID)
    text = []
    for part in parts:
        if type(part) is not dict or not set(part) <= {"text", "thought", "thoughtSignature"}:
            raise PrismError(Code.RESPONSE_INVALID)
        if type(part.get("text", "")) is not str:
            raise PrismError(Code.RESPONSE_INVALID)
        if not part.get("thought", False):
            text.append(part.get("text", ""))
    visible = "".join(text)
    if not visible and finish == "STOP":
        raise PrismError(Code.RESPONSE_INVALID)
    return visible, finish == "MAX_TOKENS"


class GeminiClient:
    def __init__(self, session):
        self.session = session

    def _url(self, profile, action):
        return BASE + profile.model_id + ":" + action

    def count(self, body: dict, profile: ModelProfile, key: str, *, cancelled=None) -> int:
        payload = {"generateContentRequest": {"model": "models/" + profile.model_id, **body}}
        value, _ = http.post_json(self.session, self._url(profile, "countTokens"), payload,
                                  {"x-goog-api-key": key}, cancelled=cancelled, timeout=30.0)
        try:
            return _int(value["totalTokens"], zero=False)
        except (KeyError, PrismError):
            raise PrismError(Code.ACCOUNTING) from None

    def generate(self, body: dict, profile: ModelProfile, key: str, *, strict: bool, cancelled=None):
        value, _ = http.post_json(self.session, self._url(profile, "generateContent"), body,
                                  {"x-goog-api-key": key}, cancelled=cancelled)
        text, truncated = candidate(value, profile)
        return text, usage(value, strict=strict), truncated
