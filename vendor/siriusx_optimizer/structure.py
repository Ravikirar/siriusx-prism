"""Ephemeral structural inspection. Only aggregate metadata leaves this module."""
from __future__ import annotations

from typing import cast

from dataclasses import dataclass
import json
from typing import Any

from .plugins.execution import invoke_method
from .plugins.registration import CallbackKind

from .tokenization import TokenCount, TokenCounter

ROLES = frozenset({"system", "developer", "user", "assistant", "tool"})


@dataclass(frozen=True, slots=True, kw_only=True)
class StructureConfig:
    # These are approximation settings, not authoritative provider framing rules.
    message_overhead_tokens: int = 3
    reply_overhead_tokens: int = 3
    document_overhead_tokens: int = 0
    tools_overhead_tokens: int = 0
    image_tokens_per_image: int = 1024
    # Set only if the provider adapter establishes this layout; otherwise tools
    # remain dynamic metadata and are not credited to the stable prefix.
    tools_before_messages: bool = False

    def __post_init__(self) -> None:
        for name in ("message_overhead_tokens", "reply_overhead_tokens", "document_overhead_tokens",
                     "tools_overhead_tokens", "image_tokens_per_image"):
            value = getattr(self, name)
            if type(value) is not int or value < 0:
                raise ValueError("Invalid structure count configuration")
        if type(self.tools_before_messages) is not bool:
            raise TypeError("tools_before_messages must be boolean")


@dataclass(frozen=True, slots=True, kw_only=True)
class StructureMetadata:
    input_tokens: int
    stable_tokens: int
    dynamic_tokens: int
    chat_turn_count: int
    retrieved_document_count: int
    duplicate_tokens: int
    low_relevance_tokens: int
    tool_schema_tokens: int
    image_count: int
    stable_prefix_reusable: bool
    tokenizer_confidence: float
    tokenizer_exact: bool = False


def _boolean(mapping: dict[str, Any], key: str, default: bool = False) -> bool:
    value = mapping.get(key, default)
    if type(value) is not bool:
        raise ValueError("Invalid boolean metadata")
    return value


def _json_count(value: Any, counter: TokenCounter) -> TokenCount:
    # Serialization is for in-memory counting only; input order is preserved.
    # It does not produce a rewritten request or a provider-exact wire encoding.
    serialized = json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    result = invoke_method(counter, "count", serialized, kind=CallbackKind.TEXT_COUNTER)
    if not isinstance(result, TokenCount):
        raise TypeError("Counter must return TokenCount")
    return result


def _content(content: Any, counter: TokenCounter, config: StructureConfig) -> tuple[int, int, float]:
    if content is None:
        return 0, 0, 0.95
    if isinstance(content, str):
        result = invoke_method(counter, "count", content, kind=CallbackKind.TEXT_COUNTER)
        if not isinstance(result, TokenCount):
            raise TypeError("Counter must return TokenCount")
        return result.estimated_token_count, 0, min(0.95, result.tokenizer_confidence)
    if not isinstance(content, list):
        raise ValueError("Invalid message content")
    tokens, images, confidence = 0, 0, 0.95
    for part in content:
        if not isinstance(part, dict):
            raise ValueError("Invalid content part")
        kind = part.get("type")
        if kind in {"text", "input_text"}:
            if not isinstance(part.get("text"), str):
                raise ValueError("Invalid text part")
            count, _, conf = _content(part["text"], counter, config)
            tokens += count
            confidence = min(confidence, conf)
        elif kind in {"image_url", "input_image"}:
            source = part.get("image_url", part.get("file_id"))
            if isinstance(source, dict):
                source = source.get("url")
            if not isinstance(source, str) or not source:
                raise ValueError("Invalid image metadata")
            images += 1
            tokens += config.image_tokens_per_image
            confidence = min(confidence, 0.1)
        elif kind == "image":
            source = part.get("source")
            if not isinstance(source, dict) or source.get("type") not in {"base64", "url"}:
                raise ValueError("Invalid image source")
            content_key = "data" if source["type"] == "base64" else "url"
            if not isinstance(source.get(content_key), str) or not source[content_key]:
                raise ValueError("Invalid image source")
            images += 1
            tokens += config.image_tokens_per_image
            confidence = min(confidence, 0.1)
        else:
            raise ValueError("Unsupported content part")
    return tokens, images, confidence


def _message(message: Any, counter: TokenCounter, config: StructureConfig) -> tuple[int, int, float, bool]:
    if not isinstance(message, dict) or message.get("role") not in ROLES or "content" not in message:
        raise ValueError("Invalid message")
    tokens, images, confidence = _content(message["content"], counter, config)
    tokens += config.message_overhead_tokens
    role_count = invoke_method(counter, "count", message["role"], kind=CallbackKind.TEXT_COUNTER)
    if not isinstance(role_count, TokenCount):
        raise TypeError("Counter must return TokenCount")
    tokens += role_count.estimated_token_count
    confidence = min(confidence, role_count.tokenizer_confidence)
    for key in ("name", "tool_call_id", "tool_calls"):
        if key in message:
            if key == "tool_calls" and not isinstance(message[key], list):
                raise ValueError("Invalid tool calls")
            if key != "tool_calls" and not isinstance(message[key], str):
                raise ValueError("Invalid message identifier")
            result = _json_count(message[key], counter)
            tokens += result.estimated_token_count
            confidence = min(confidence, result.tokenizer_confidence)
    static = _boolean(message, "static", message["role"] in {"system", "developer"})
    # Tool outputs, function calls, and images are never inferred to be invariant.
    static = static and not images and "tool_calls" not in message and message["role"] != "tool"
    return tokens, images, confidence, static


def _inspect_structure(request: dict[str, Any], counter: TokenCounter,
                       config: StructureConfig) -> StructureMetadata:
    if not isinstance(request, dict) or not isinstance(request.get("messages"), list):
        raise ValueError("Messages array required")
    messages = request["messages"]
    tools = request.get("tools", [])
    examples = request.get("few_shot_examples", [])
    documents = request.get("retrieved_documents", [])
    if not all(isinstance(value, list) for value in (tools, examples, documents)):
        raise ValueError("Invalid structured arrays")
    if any(not isinstance(tool, dict) for tool in tools):
        raise ValueError("Invalid tool definition")
    if "system" in request and not isinstance(request["system"], str):
        raise ValueError("Invalid system instruction")
    total, stable, images, turns = 0, 0, 0, 0
    confidence = 0.95  # Framing and per-part token boundaries remain estimated.
    prefix_open = True
    tool_tokens = 0
    if tools:
        result = _json_count(tools, counter)
        tool_tokens = result.estimated_token_count + config.tools_overhead_tokens
        confidence = min(confidence, result.tokenizer_confidence)
    tools_static = _boolean(request, "tools_static", True)
    if "system" in request:
        count, _, conf, _ = _message({"role": "system", "content": request["system"]}, counter, config)
        total += count
        stable += count
        confidence = min(confidence, conf)
    if config.tools_before_messages and tools:
        total += tool_tokens
        if tools_static:
            stable += tool_tokens
        else:
            prefix_open = False
    for group, is_example in ((examples, True), (messages, False)):
        for message in group:
            count, image_count, conf, static = _message(message, counter, config)
            if is_example and "static" not in message:
                # Top-level few-shot examples are explicit static material, but
                # multimodal/tool-call examples remain conservative and dynamic.
                static = not image_count and "tool_calls" not in message and message["role"] != "tool"
            if prefix_open and static:
                stable += count
            else:
                prefix_open = False
            total += count
            images += image_count
            confidence = min(confidence, conf)
            if not is_example and message["role"] == "user":
                turns += 1
    if not config.tools_before_messages:
        total += tool_tokens
    duplicates, low_relevance = 0, 0
    seen: set[str] = set()  # Ephemeral exact values; no exported fingerprints.
    for document in documents:
        if not isinstance(document, dict) or not isinstance(document.get("content"), str):
            raise ValueError("Invalid retrieved document")
        text = document["content"]
        result = invoke_method(counter, "count", text, kind=CallbackKind.TEXT_COUNTER)
        if not isinstance(result, TokenCount):
            raise TypeError("Counter must return TokenCount")
        count = result.estimated_token_count
        total += count + config.document_overhead_tokens
        confidence = min(confidence, result.tokenizer_confidence)
        if text and text in seen:
            duplicates += count
        else:
            seen.add(text)
        if not _boolean(document, "relevant", True):
            low_relevance += count  # Explicit caller annotation, not semantic inference.
    total += config.reply_overhead_tokens
    return StructureMetadata(input_tokens=total, stable_tokens=stable, dynamic_tokens=total-stable,
        chat_turn_count=turns, retrieved_document_count=len(documents), duplicate_tokens=duplicates,
        low_relevance_tokens=low_relevance, tool_schema_tokens=tool_tokens, image_count=images,
        stable_prefix_reusable=stable > 0, tokenizer_confidence=confidence)


def inspect_structure(request: dict[str, Any], counter: TokenCounter,
                      config: StructureConfig = StructureConfig()) -> StructureMetadata:
    """Return only aggregates, sanitizing errors and discarding failed raw frames."""
    failed = False
    result = None
    try:
        result = _inspect_structure(request, counter, config)
    except Exception:
        failed = True
    if failed:
        del request, counter
        raise ValueError("Malformed or unsupported request structure")
    return cast(StructureMetadata, result)
