"""Repair only the failed lint check and affected Beta.4 package checks."""
import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from xml.etree import ElementTree

import release_gate as gate

OUT = gate.OUT
SOURCE = gate.SOURCE
RELEASE = gate.RELEASE
GATE = gate.GATE
FINAL_DIST = RELEASE / 'dist-stage10'
INSTALLED = GATE / 'installed-stage10'


def run(label, args, *, cwd=gate.ROOT, env=None):
    result = subprocess.run(args, cwd=cwd, env=env, capture_output=True,
        text=True, encoding='utf-8', errors='replace', timeout=180, check=False)
    (GATE / f'{label}.log').write_text(result.stdout + result.stderr, encoding='utf-8')
    print(json.dumps({'check': label, 'exit': result.returncode}), flush=True)
    return result.returncode


def main():
    if (GATE / 'RESULT_FINAL.json').exists() or (RELEASE / 'RELEASE_IDENTITY.json').exists():
        raise RuntimeError('STAGE10_FINAL_GATE_ALREADY_EXISTS')
    initial = json.loads((GATE / 'RESULT.json').read_text(encoding='utf-8'))
    if (initial['python_total']['failed'] or initial['safety_total']['failed']
            or any(row['exit'] for row in initial['python'].values())
            or any(row['exit'] for row in initial['safety'].values())
            or any(row['exit'] for row in initial['frontend'].values())
            or any(not value for name, value in initial['checks'].items() if name != 'ruff')):
        raise RuntimeError('UNRELATED_GATE_FAILURE')
    env = os.environ.copy()
    for name in tuple(env):
        if any(part in name.upper() for part in ('API_KEY', 'ACCESS_TOKEN', 'AUTHORIZATION', 'GEMINI_KEY', 'OPENAI_KEY')):
            env.pop(name, None)
    roots = [SOURCE, OUT / 'siriusx-beta3', OUT / 'siriusx-beta2', OUT / 'siriusx',
             OUT / 'siriusx-beta2-dedupe-investigation', gate.ROOT / 'work/beta2-crypto-deps']
    env['PYTHONPATH'] = os.pathsep.join(map(str, roots))
    env['SIRIUSX_PARENT_LEDGER_PATH'] = str(OUT / 'STAGING_BUDGET_LEDGER.json')
    env['PYTHONIOENCODING'] = 'utf-8'
    targeted_xml = GATE / 'beta4-final.xml'
    tests = run('beta4-final-tests', [sys.executable, '-m', 'pytest', '-q',
        '-p', 'no:cacheprovider', '--basetemp', str(GATE / 'temp/beta4-final'),
        '--junitxml', str(targeted_xml), 'tests/test_private_beta.py'], cwd=SOURCE, env=env)
    ruff = run('ruff-beta4-repair', [sys.executable, '-m', 'ruff', 'check',
        str(SOURCE / 'siriusx_beta4'), str(SOURCE / 'tests'), str(SOURCE / 'packaged_smoke.py')], env=env)
    mypy = run('mypy-beta4-repair', [sys.executable, '-m', 'mypy',
        '--follow-imports=silent', '--ignore-missing-imports', str(SOURCE / 'siriusx_beta4')], env=env)
    wheel = list(FINAL_DIST.glob('*.whl'))
    if len(wheel) != 1:
        raise RuntimeError('REPAIRED_PACKAGE_MISSING')
    if INSTALLED.exists():
        install = 0
    else:
        INSTALLED.mkdir()
        install = run('installed-package-repair', [sys.executable, '-m', 'pip', 'install',
            '--no-index', '--no-deps', '--target', str(INSTALLED), str(wheel[0])], env=env)
    packaged_env = {**env, 'PYTHONPATH': os.pathsep.join(map(str, [INSTALLED, *roots[1:]]))}
    packaged = (run('packaged-gateway-repair', [sys.executable,
        str(SOURCE / 'packaged_smoke.py'), str(INSTALLED)], env=packaged_env)
        if install == 0 else 1)
    gate.DIST = FINAL_DIST
    clean = gate.secret_scan()
    frozen = gate.frozen_identity()
    root = ElementTree.parse(targeted_xml).getroot()
    suite = next(root.iter('testsuite')).attrib
    targeted = {'passed': int(suite['tests']) - int(suite['failures']) - int(suite['errors']) - int(suite['skipped']),
                'failed': int(suite['failures']) + int(suite['errors'])}
    result = {**initial, 'version': '0.1.0-beta.4', 'initial_gate_result': 'RUFF_ONLY_FAILURE',
        'targeted_repair': targeted, 'frozen_identity': frozen,
        'final_dist': 'dist-stage10', 'checks': {**initial['checks'],
            'ruff': ruff == 0, 'mypy': mypy == 0,
            'install': install == 0, 'packaged_gateway': packaged == 0, 'secret_scan': clean}}
    result['passed'] = (tests == ruff == mypy == install == packaged == 0 and targeted['failed'] == 0
        and targeted['passed'] == 8 and clean
        and all(row['verified'] == row['total'] for row in frozen.values()))
    (GATE / 'RESULT_FINAL.json').write_text(json.dumps(result, indent=2, sort_keys=True) + '\n', encoding='utf-8')
    if result['passed']:
        names = [path for path in SOURCE.rglob('*') if path.is_file()
            and path.suffix in {'.py', '.mjs', '.css', '.html', '.md', '.toml'}
            and not any(part in {'build', '__pycache__', 'siriusx_prism_beta4_overlay.egg-info'}
                        for part in path.relative_to(SOURCE).parts)]
        identity = {'version': '0.1.0-beta.4', 'kind': 'PRIVATE_USER_BETA_NOT_DEPLOYED',
            'source_sha256': {str(path.relative_to(SOURCE)).replace('\\', '/'): gate.digest(path) for path in names},
            'dist_sha256': {path.name: gate.digest(path) for path in FINAL_DIST.iterdir() if path.is_file()},
            'rc1_beta2_beta3_unchanged': True, 'provider_calls': 0,
            'gate_result_sha256': gate.digest(GATE / 'RESULT_FINAL.json')}
        (RELEASE / 'RELEASE_IDENTITY.json').write_text(json.dumps(identity, indent=2, sort_keys=True) + '\n', encoding='utf-8')
    print(json.dumps({'final_gate': 'PASS' if result['passed'] else 'FAIL',
        'python': result['python_total'], 'safety': result['safety_total'],
        'targeted_repair': targeted, 'mypy': mypy == 0, 'ruff': ruff == 0,
        'packaged_gateway': packaged == 0, 'secret_scan': clean}), flush=True)
    return 0 if result['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
