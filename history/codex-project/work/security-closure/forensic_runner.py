"""Test-only audit of native/SQL/process activity; never records request values."""
import json
from pathlib import Path
import sys


if __name__ == '__main__':
    events = {'sqlite_connect': 0, 'shell_execution': 0, 'subprocess_executables': set(), 'native_libraries': set(), 'sql_imports': set()}
    def audit(event, args):
        if event == 'sqlite3.connect': events['sqlite_connect'] += 1
        elif event == 'os.system': events['shell_execution'] += 1
        elif event == 'subprocess.Popen': events['subprocess_executables'].add(str(args[0]))
        elif event == 'ctypes.dlopen': events['native_libraries'].add(str(args[0]))
        elif event == 'import' and args[0] in ('sqlite3', '_sqlite3'): events['sql_imports'].add(args[0])
    sys.addaudithook(audit)
    from artifact_probe import run_tests
    status = run_tests()
    result = {key: sorted(value) if isinstance(value, set) else value for key, value in events.items()}
    result['sqlite_modules_loaded'] = sorted(name for name in sys.modules if name.startswith(('sqlite3', '_sqlite3')))
    result['mapped_native_libraries'] = sorted({line.split()[-1] for line in Path('/proc/self/maps').read_text().splitlines() if '/' in line and '.so' in line})
    result['scope'] = 'Parent-side audit hooks during 24 installed-wheel tests; child coverage supplemented by live host maps and static registered-plugin review'
    print('FORENSIC_RESULT=' + json.dumps(result, sort_keys=True))
    raise SystemExit(status)
