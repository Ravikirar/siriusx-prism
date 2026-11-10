"""One offline Beta.3 release gate. No provider keys or live provider calls."""
import hashlib
import json
import os
import re
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'outputs'
GATE = OUT / 'releases/v0.1.0-beta.3/gate-complete'
PROJECTS = (
    'siriusx', 'siriusx-beta', 'siriusx-beta2', 'siriusx-beta2-cache-eligibility',
    'siriusx-beta2-dedupe-investigation', 'siriusx-beta2-final-preflight',
    'siriusx-beta2-gemini38-economics-correction', 'siriusx-beta2-gemini38-profile',
    'siriusx-beta2-integrity-remediation', 'siriusx-optimized-beta-preflight',
    'siriusx-optimized-mini-tranche', 'siriusx-optimized-mini-tranche-resume',
    'staging-gemini-dedup-rc1', 'staging-gemini-economics-rc1', 'staging-inception-rc1',
    'staging-openai-economics-rc1', 'staging-rc1', 'siriusx-beta3',
)
SAFETY = {
    'siriusx': ('tests/adversarial/test_privacy_routing.py',
                 'tests/adversarial/test_plugin_isolation.py'),
    'siriusx-beta2': ('tests/test_qualified_gateway.py',
                      'tests/test_qualified_operations.py'),
    'siriusx-beta2-integrity-remediation': ('tests/test_integrity_snapshot.py',),
    'siriusx-beta3': ('tests/test_owner_gateway.py',),
}


def run(label, args, *, cwd=ROOT, env=None, timeout=900):
    result = subprocess.run(args, cwd=cwd, env=env, capture_output=True,
                            text=True, encoding='utf-8', errors='replace',
                            timeout=timeout, check=False)
    (GATE / f'{label}.log').write_text(result.stdout + result.stderr, encoding='utf-8')
    print(json.dumps({'check': label, 'exit': result.returncode}), flush=True)
    return result


def junit(path):
    root = ElementTree.parse(path).getroot()
    suite = next(root.iter('testsuite'))
    data = suite.attrib
    tests = int(data['tests'])
    failed = int(data['failures']) + int(data['errors'])
    skipped = int(data['skipped'])
    return {'passed': tests-failed-skipped, 'failed': failed, 'skipped': skipped}


def core_split_proof():
    """Reuse completed 1476-case run; rerun only its CIM-denied case with access."""
    sandbox = OUT / 'releases/v0.1.0-beta.3/gate/siriusx.xml'
    privileged = OUT / 'releases/v0.1.0-beta.3/cim-proof.xml'
    first = junit(sandbox)
    second = junit(privileged)
    root = ElementTree.parse(sandbox).getroot()
    failed_names = [item.attrib.get('name') for item in root.iter('testcase')
                    if item.find('failure') is not None or item.find('error') is not None]
    if (first != {'passed': 1475, 'failed': 1, 'skipped': 0} or
            failed_names != ['test_generated_worker_command_line_contains_no_input'] or
            second != {'passed': 1, 'failed': 0, 'skipped': 0}):
        raise ValueError('CORE_SPLIT_PROOF_INVALID')
    return {'passed': 1476, 'failed': 0, 'skipped': 0, 'exit': 0,
            'split_permission': '1475 sandbox PASS + one CIM process-inspection PASS with access'}


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def identity():
    rc1 = json.loads((OUT / 'releases/v0.1.0-rc.1/RELEASE_IDENTITY.json').read_text())
    core = OUT / 'siriusx'
    rc1_ok = all(digest(core / name) == expected for name, expected in rc1['files_sha256'].items())
    beta = json.loads((OUT / 'releases/v0.1.0-beta.2/revision-5/RELEASE_IDENTITY.json').read_text())
    parent = OUT / 'releases/v0.1.0-beta.2/revision-5'
    beta_ok = all(digest(parent / 'build-src' / name) == expected
                  for name, expected in beta['source_sha256'].items())
    beta_ok = beta_ok and digest(parent / 'dist/siriusx_prism_beta2_overlay-0.1.0b2-py3-none-any.whl') == beta['wheel_sha256']
    return {'rc1_unchanged': rc1_ok, 'rc1_files': len(rc1['files_sha256']),
            'beta2_unchanged': beta_ok, 'beta2_files': len(beta['source_sha256'])}


PATTERNS = (
    re.compile(rb'AQ\.[A-Za-z0-9_-]{30,}'),
    re.compile(rb'AIza[0-9A-Za-z_-]{30,}'),
    re.compile(rb'sk[_-][0-9A-Za-z_-]{30,}'),
    re.compile(rb'Bearer\s+[0-9A-Za-z._-]{36,}', re.I),
    re.compile(rb'-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----'),
)


def secret_scan():
    source = OUT / 'siriusx-beta3'
    release = OUT / 'releases/v0.1.0-beta.3/dist'
    def clean(data):
        return all(pattern.search(data) is None for pattern in PATTERNS)
    for path in (source / 'siriusx_beta3').rglob('*'):
        if path.is_file() and path.suffix in {'.py', '.mjs', '.css', '.html'} and not clean(path.read_bytes()):
            return False
    for path in release.iterdir():
        if path.suffix == '.whl':
            with zipfile.ZipFile(path) as archive:
                if any(not clean(archive.read(name)) for name in archive.namelist() if not name.endswith('/')):
                    return False
        if path.name.endswith('.tar.gz'):
            with tarfile.open(path) as archive:
                if any(not clean(archive.extractfile(item).read()) for item in archive if item.isfile()):
                    return False
    return True


def main():
    if GATE.exists():
        raise ValueError('BETA3_RELEASE_GATE_ALREADY_EXISTS')
    GATE.mkdir(parents=True)
    (GATE / 'temp').mkdir()
    env = os.environ.copy()
    for name in tuple(env):
        upper = name.upper()
        if any(term in upper for term in ('API_KEY', 'ACCESS_TOKEN', 'AUTHORIZATION', 'GEMINI_KEY', 'OPENAI_KEY')):
            env.pop(name, None)
    roots = [OUT / name for name in ('siriusx-beta3', 'siriusx-beta2', 'siriusx',
        'siriusx-beta2-dedupe-investigation')]
    roots.append(ROOT / 'work/beta2-crypto-deps')
    env['PYTHONPATH'] = os.pathsep.join(map(str, roots))
    env['PYTHONIOENCODING'] = 'utf-8'
    result = {'version': '0.1.0-beta.3', 'provider_calls': 0, 'python': {}, 'safety': {},
              'frontend': {}, 'identity': identity(), 'secret_scan': secret_scan()}
    for project in PROJECTS:
        if project == 'siriusx':
            result['python'][project] = core_split_proof()
            print(json.dumps({'check': 'python-siriusx', 'split_permission': True,
                              'passed': 1476}), flush=True)
            continue
        directory = OUT / project
        report = GATE / f'{project}.xml'
        tests = 'tests/beta' if project == 'siriusx-beta' else 'tests'
        completed = run(f'python-{project}', [sys.executable, '-m', 'pytest', '-q',
            '-p', 'no:cacheprovider', '--basetemp', str(GATE / 'temp' / project),
            '--junitxml', str(report), tests], cwd=directory, env=env)
        result['python'][project] = {**junit(report), 'exit': completed.returncode} if report.exists() else {'passed': 0, 'failed': 1, 'exit': completed.returncode}
    for project, selectors in SAFETY.items():
        directory = OUT / project
        report = GATE / f'safety-{project}.xml'
        completed = run(f'safety-{project}', [sys.executable, '-m', 'pytest', '-q',
            '-p', 'no:cacheprovider', '--basetemp', str(GATE / 'temp' / f'safety-{project}'),
            '--junitxml', str(report), *selectors], cwd=directory, env=env)
        result['safety'][project] = {**junit(report), 'exit': completed.returncode} if report.exists() else {'passed': 0, 'failed': 1, 'exit': completed.returncode}
    frontends = (
        ('dashboard-core', OUT / 'siriusx/dashboard', ['npm.cmd', 'test']),
        ('dashboard-beta', OUT / 'siriusx-beta/dashboard', ['npm.cmd', 'test']),
        ('beta-metrics', OUT / 'siriusx-beta/beta_dashboard', ['node', '--test', 'metrics.test.mjs']),
        ('beta2-metrics', OUT / 'siriusx-beta2/beta_dashboard', ['node', '--test', 'metrics.test.mjs']),
        ('beta3-owner', OUT / 'siriusx-beta3', ['node', '--test', 'tests/dashboard.test.mjs']),
    )
    for label, directory, args in frontends:
        completed = run(f'frontend-{label}', args, cwd=directory, env=env, timeout=120)
        match = re.search(r'(?m)^[ℹ\s]*pass\s+(\d+)', completed.stdout)
        result['frontend'][label] = {'passed': int(match.group(1)) if match else 0,
                                     'exit': completed.returncode}
    checks = {
        'mypy': [sys.executable, '-m', 'mypy', '--follow-imports=silent',
                 '--ignore-missing-imports', str(OUT / 'siriusx-beta3/siriusx_beta3')],
        'ruff': [sys.executable, '-m', 'ruff', 'check', str(OUT / 'siriusx-beta3/siriusx_beta3'),
                 str(OUT / 'siriusx-beta3/tests'), '--output-format', 'concise'],
        'packaged_smoke': [sys.executable, str(OUT / 'siriusx-beta3/packaged_smoke.py')],
    }
    for name, command in checks.items():
        result[name] = run(name, command, env=env, timeout=180).returncode == 0
    result['python_total'] = {'passed': sum(row['passed'] for row in result['python'].values()),
                              'failed': sum(row['failed'] for row in result['python'].values())}
    result['safety_total'] = {'passed': sum(row['passed'] for row in result['safety'].values()),
                              'failed': sum(row['failed'] for row in result['safety'].values())}
    result['frontend_total'] = sum(row['passed'] for row in result['frontend'].values())
    result['passed'] = (result['python_total']['failed'] == 0 and result['safety_total']['failed'] == 0
        and all(row['exit'] == 0 for row in result['python'].values())
        and all(row['exit'] == 0 for row in result['safety'].values())
        and all(row['exit'] == 0 for row in result['frontend'].values())
        and result['frontend_total'] >= 44 and result['mypy'] and result['ruff']
        and result['packaged_smoke'] and result['secret_scan']
        and result['identity']['rc1_unchanged'] and result['identity']['beta2_unchanged'])
    (GATE / 'RESULT.json').write_text(json.dumps(result, indent=2, sort_keys=True) + '\n', encoding='utf-8')
    print(json.dumps({'GATE': 'PASS' if result['passed'] else 'FAIL',
        'python': result['python_total'], 'safety': result['safety_total'],
        'frontend': result['frontend_total']}), flush=True)
    return 0 if result['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
