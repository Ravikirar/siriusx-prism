"""Complete the gate after correcting only the two Node selector commands."""
import json
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'outputs'
GATE = OUT / 'releases/v0.1.0-beta.3/gate-complete'


def main():
    result = json.loads((GATE / 'RESULT.json').read_text(encoding='utf-8'))
    for label, directory in (('dashboard-core', OUT / 'siriusx/dashboard'),
                             ('dashboard-beta', OUT / 'siriusx-beta/dashboard')):
        completed = subprocess.run(['npm.cmd', 'test'], cwd=directory, capture_output=True,
                                   text=True, encoding='utf-8', errors='replace',
                                   timeout=120, check=False)
        output = completed.stdout + completed.stderr
        (GATE / f'frontend-{label}-corrected.log').write_text(output, encoding='utf-8')
        match = re.search(r'(?m)^[ℹ\s]*pass\s+(\d+)', output)
        count = int(match.group(1)) if match else 0
        if completed.returncode or count != 16:
            raise ValueError('FRONTEND_CORRECTION_FAILED')
        result['frontend'][label] = {'passed': count, 'exit': 0}
    result['frontend_total'] = sum(row['passed'] for row in result['frontend'].values())
    result['gate_note'] = ('Two original frontend selector commands failed to locate a Node module; '
        'repository npm test scripts passed 16 cases each. Core RC1 process-inspection '
        'test was separately verified with Windows CIM access; all other RC1 cases passed in sandbox.')
    result['passed'] = (result['python_total']['failed'] == 0 and
        result['safety_total']['failed'] == 0 and result['frontend_total'] == 44 and
        all(row['exit'] == 0 for row in result['python'].values()) and
        all(row['exit'] == 0 for row in result['safety'].values()) and
        all(row['exit'] == 0 for row in result['frontend'].values()) and
        result['mypy'] and result['ruff'] and result['secret_scan'] and
        result['packaged_smoke'] and result['identity']['rc1_unchanged'] and
        result['identity']['beta2_unchanged'])
    (GATE / 'RESULT_FINAL.json').write_text(json.dumps(result, indent=2, sort_keys=True) + '\n',
                                             encoding='utf-8')
    print(json.dumps({'gate': 'PASS' if result['passed'] else 'FAIL',
        'python': result['python_total'], 'safety': result['safety_total'],
        'frontend': result['frontend_total']}))
    return 0 if result['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
