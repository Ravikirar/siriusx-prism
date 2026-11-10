"""Request-local cancellation/deadline metadata. Never sent to a worker."""
from contextvars import ContextVar
from dataclasses import dataclass
from threading import Event
from typing import Callable


@dataclass(frozen=True, slots=True, kw_only=True)
class PluginScope:
    cancelled: Event
    remaining_seconds: Callable[[], float]


CURRENT_PLUGIN_SCOPE: ContextVar[PluginScope | None] = ContextVar("siriusx_plugin_scope", default=None)


def remaining_budget(scope):
    """Only the shipped budget clock is callable; unknown clock hooks are rejected."""
    from types import MethodType
    from ..gateway.budgets import BudgetTracker
    if type(scope) is not PluginScope or type(scope.cancelled) is not Event:
        raise ValueError("Typed cancellation scope required")
    clock = scope.remaining_seconds
    if type(clock) is not MethodType or type(clock.__self__) is not BudgetTracker or clock.__func__ is not BudgetTracker.remaining:
        raise ValueError("Shipped budget clock required")
    from .execution import invoke_method
    return invoke_method(clock.__self__, 'remaining')
