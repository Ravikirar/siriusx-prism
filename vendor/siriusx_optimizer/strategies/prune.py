"""Remove whole explicitly irrelevant AND adapter-authorized retrieved chunks."""
from ..enums import ReasonCode, Strategy
from .base import BaseStrategy, protected_chunk


class PruneContextStrategy(BaseStrategy):
    strategy = Strategy.PRUNE_CONTEXT

    def _strategy_preconditions(self, request, context):
        if not context.policy.allow_context_pruning:
            return ReasonCode.POLICY_RESTRICTED

    def _transform(self, request, context):
        if "retrieved_documents" not in request:
            return request
        permissions = context.chunk_permissions
        request["retrieved_documents"] = [document for index, document in enumerate(request["retrieved_documents"])
            if not (index in permissions.prune_indices and document.get("relevant") is False and not protected_chunk(document, index, permissions))]
        return request


from ..plugins.execution import _register_internal_type
_register_internal_type(PruneContextStrategy)
