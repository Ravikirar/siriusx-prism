from pathlib import Path
root=Path(__file__).resolve().parent.parent/'outputs'/'siriusx'
for relative in ['tests/test_gateway.py','tests/adversarial/conftest.py']:
    file=root/relative
    text=file.read_text(encoding='utf-8')
    text=text.replace('import pytest\n','import pytest\nfrom siriusx_optimizer.plugins import PluginSupervisor, PluginLimits\nfrom siriusx_optimizer.gateway.budgets import ExecutionBudgets\n')
    text=text.replace('pipeline = GatewayPipeline(providers,', 'pipeline = GatewayPipeline(providers,')
    line=next(line for line in text.splitlines() if 'pipeline = GatewayPipeline(' in line)
    replacement=line[:-1]+', callback_supervisor=PluginSupervisor(PluginLimits(plugin_execution_timeout_ms=3000)), budgets=ExecutionBudgets(planner_max_ms=3000, optimizer_max_ms=5000, evaluator_max_ms=5000, total_optimization_max_ms=30000))'
    text=text.replace(line,replacement)
    file.write_text(text,encoding='utf-8')
