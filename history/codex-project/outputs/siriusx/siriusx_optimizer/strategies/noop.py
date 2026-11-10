from ..enums import Strategy
from .base import BaseStrategy


class NoOpStrategy(BaseStrategy):
    strategy = Strategy.NO_OP

    def _transform(self, request, context):
        return request


from ..plugins.execution import _register_internal_type
_register_internal_type(NoOpStrategy)
