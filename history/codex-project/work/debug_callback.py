import sys
from pathlib import Path
repo = Path(__file__).resolve().parent.parent / 'outputs' / 'siriusx'
sys.path[:0] = [str(repo), str(repo/'tests'), str(repo.parent.parent/'work'/'test-deps'), str(repo.parent.parent/'work'/'gateway-deps')]
if __name__ == '__main__':
    from test_evaluation import PassingEvaluator
    from siriusx_optimizer.plugins.execution import invoke_method, execution_scope
    from siriusx_optimizer.plugins.supervisor import PluginSupervisor
    from siriusx_optimizer.plugins.models import PluginLimits
    from siriusx_optimizer.plugins.registration import register_method
    service = PluginSupervisor(PluginLimits(plugin_execution_timeout_ms=5000))
    print(register_method(PassingEvaluator(), 'evaluate').metadata())
    with execution_scope(service):
        try:
            print(invoke_method(PassingEvaluator(), 'evaluate', 'a', 'b'))
        except Exception as error:
            print(type(error).__name__, str(error))
    print(service.stats)
    service.close()
