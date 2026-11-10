"""Explicit isolation startup budgets for synthetic callback fixtures.

No test trust exemptions: callbacks still spawn and cross the real supervisor.
Tests that exercise a deadline create their own tighter supervisor/scope.
"""
import pytest
from siriusx_optimizer.plugins import PluginSupervisor, PluginLimits
from siriusx_optimizer.plugins.execution import execution_scope


@pytest.fixture(autouse=True)
def isolated_fixture_startup_budget():
    service = PluginSupervisor(PluginLimits(plugin_execution_timeout_ms=3000))
    try:
        with execution_scope(service):
            yield
    finally:
        service.close()
