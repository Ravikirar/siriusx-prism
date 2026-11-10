from pathlib import Path
import sys
base=Path(__file__).resolve().parent
sys.path.insert(0,str(base/'quality-tools'))
sys.path.insert(0,str(base/'gateway-deps'))
from mypy import api
repo=base.parent/'outputs'/'siriusx'
common=['--ignore-missing-imports','--follow-imports=silent','--cache-dir='+str(base/'mypy-cache')]
new=['plugins/execution.py','plugins/registration.py','plugins/legacy_codec.py','plugins/legacy_worker.py','gateway/async_transport.py']
for arguments in [common+[str(repo/'siriusx_optimizer')],common+['--check-untyped-defs']+[str(repo/'siriusx_optimizer'/p) for p in new],common+['--check-untyped-defs','--platform','linux']+[str(repo/'siriusx_optimizer'/p) for p in new]]:
    out,err,code=api.run(arguments)
    print(out,err,end='')
    if code: raise SystemExit(code)
