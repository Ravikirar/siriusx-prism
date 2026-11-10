"""Exact full-unit equality plus trusted removal permission; no fuzzy matching."""
from ..enums import Strategy
from .base import BaseStrategy, protected_chunk
from ..ephemeral_index import unit_key


class DeduplicateStrategy(BaseStrategy):
    strategy = Strategy.DEDUPLICATE

    def _transform(self, request, context):
        if "retrieved_documents" not in request:
            return request
        kept = []
        seen = set()
        permissions = context.chunk_permissions
        for index, document in enumerate(request["retrieved_documents"]):
            key = unit_key(document)
            duplicate = document["content"] and key in seen
            if duplicate and index in permissions.deduplicate_indices and not protected_chunk(document, index, permissions):
                continue
            kept.append(document)
            seen.add(key)
        request["retrieved_documents"] = kept
        return request


from ..plugins.execution import _register_internal_type
_register_internal_type(DeduplicateStrategy)
