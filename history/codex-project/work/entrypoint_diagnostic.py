from siriusx_optimizer.runtime import main
from siriusx_optimizer.operational_logging import MetadataFormatter
from siriusx_optimizer.plugins.supervisor import PluginSupervisor
import logging
MetadataFormatter.format = lambda self, record: logging.Formatter.format(self, record)
original = PluginSupervisor._new_idle_worker
def diagnostic(self):
    try:
        return original(self)
    except Exception as error:
        print(type(error).__name__, str(error), flush=True)
        raise
PluginSupervisor._new_idle_worker = diagnostic
if __name__ == '__main__':
    main()
