"""One-to-one authorized chunk compression; no paid clients or default claims."""
from typing import Protocol
from dataclasses import dataclass, field
from ..post_execution import ExecutionObservation
from ..plugins.execution import invoke_method
from ..plugins.registration import CallbackKind
from ..enums import ReasonCode, Strategy
from .base import BaseStrategy, protected_chunk, TransformationResult


@dataclass(frozen=True, slots=True, kw_only=True)
class CompressorOutput:
    chunks: tuple[str, ...] = field(repr=False)
    observation: ExecutionObservation = ExecutionObservation()


class Compressor(Protocol):
    """Trusted local hook: no retention, logging, or transmission of input text."""
    def compress(self, chunks: tuple[str, ...]) -> tuple[str, ...] | CompressorOutput: ...


class IdentityCompressor:
    """Local stub. Preserves text and honestly produces no savings."""
    def compress(self, chunks: tuple[str, ...]) -> tuple[str, ...]:
        return chunks


class SemanticCompressionStrategy(BaseStrategy):
    strategy = Strategy.SEMANTIC_COMPRESSION
    exception_reason = ReasonCode.COMPRESSOR_FAILED

    def __init__(self, compressor: Compressor | None = None):
        self._compressor = compressor

    def _strategy_preconditions(self, request, context):
        if not context.policy.allow_semantic_compression or not context.features.semantic_compression_allowed:
            return ReasonCode.POLICY_RESTRICTED
        if self._compressor is None:
            return ReasonCode.CAPABILITY_UNAVAILABLE

    def _transform(self, request, context):
        documents = request.get("retrieved_documents", [])
        permissions = context.chunk_permissions
        indices = tuple(i for i in sorted(permissions.compress_indices) if not protected_chunk(documents[i], i, permissions))
        if not indices:
            return request
        compressed = invoke_method(self._compressor, "compress", tuple(documents[i]["content"] for i in indices), kind=CallbackKind.COMPRESSOR)
        observation = None
        if type(compressed) is CompressorOutput:
            observation = compressed.observation
            compressed = compressed.chunks
        if type(compressed) is not tuple or len(compressed) != len(indices) or any(type(text) is not str or not text for text in compressed):
            raise ValueError("Compressor must preserve chunk correspondence")
        for index, text in zip(indices, compressed):
            documents[index]["content"] = text
        return request if observation is None else TransformationResult(request=request, observation=observation)


from ..plugins.execution import _register_internal_type
_register_internal_type(SemanticCompressionStrategy)
_register_internal_type(IdentityCompressor)
