"""One offline Stage 10 regression and package gate; no provider credentials/calls."""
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
SOURCE = OUT / 'siriusx-beta4'
RELEASE = OUT / 'releases/v0.1.0-beta.4'
GATE = RELEASE / 'gate'
DIST = RELEASE / 'dist'
PROJECTS = (
    'siriusx', 'siriusx-beta', 'siriusx-beta2', 'siriusx-beta2-cache-eligibility',
    'siriusx-beta2-dedupe-investigation', 'siriusx-beta2-final-preflight',
    'siriusx-beta2-gemini38-economics-correction', 'siriusx-beta2-gemini38-profile',
    'siriusx-beta2-integrity-remediation', 'siriusx-optimized-beta-preflight',
    'siriusx-optimized-mini-tranche', 'siriusx-optimized-mini-tranche-resume',
    'staging-gemini-dedup-rc1', 'staging-gemini-economics-rc1', 'staging-inception-rc1',
    'staging-openai-economics-rc1', 'staging-rc1', 'siriusx-beta3', 'siriusx-beta4',
)
SAFETY = {
    'siriusx': ('tests/adversarial/test_privacy_routing.py',
                 'tests/adversarial/test_plugin_isolation.py'),
    'siriusx-beta2': ('tests/test_qualified_gateway.py', 'tests/test_qualified_operations.py'),
    'siriusx-beta2-integrity-remediation': ('tests/test_integrity_snapshot.py',),
    'siriusx-beta3': ('tests/test_owner_gateway.py',),
    'siriusx-beta4': ('tests/test_private_beta.py',),
}
FRONTEND = (
    ('dashboard-core', OUT / 'siriusx/dashboard', ('npm.cmd', 'test')),
    ('dashboard-beta', OUT / 'siriusx-beta/dashboard', ('npm.cmd', 'test')),
    ('beta-metrics', OUT / 'siriusx-beta/beta_dashboard', ('node', '--test', 'metrics.test.mjs')),
    ('beta2-metrics', OUT / 'siriusx-beta2/beta_dashboard', ('node', '--test', 'metrics.test.mjs')),
    ('beta3-owner', OUT / 'siriusx-beta3', ('node', '--test', 'tests/dashboard.test.mjs')),
    ('beta4-private', SOURCE, ('node', '--test', 'tests/dashboard.test.mjs')),
)
PATTERNS = (
    re.compile(rb'AQ\.[A-Za-z0-9_-]{30,}'),
    re.compile(rb'AIza[0-9A-Za-z_-]{30,}'),
    re.compile(rb'sk[_-][0-9A-Za-z_-]{30,}'),
    re.compile(rb'Bearer\s+[0-9A-Za-z._-]{36,}', re.I),
    re.compile(rb'-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----'),
)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run(label, command, *, cwd=ROOT, env=None, timeout=1200):
    print(json.dumps({'starting': label}), flush=True)
    try:
        value = subprocess.run(command, cwd=cwd, env=env, capture_output=True,
            text=True, encoding='utf-8', errors='replace', timeout=timeout, check=False)
        (GATE / f'{label}.log').write_text(value.stdout + value.stderr, encoding='utf-8')
        code = value.returncode
    except subprocess.TimeoutExpired:
        (GATE / f'{label}.log').write_text('TIMEOUT\n', encoding='utf-8')
        code = 124
    print(json.dumps({'finished': label, 'exit': code}), flush=True)
    return code


def junit(path):
    root = ElementTree.parse(path).getroot()
    suite = next(root.iter('testsuite'))
    item = suite.attrib
    tests = int(item['tests'])
    failed = int(item['failures']) + int(item['errors'])
    skipped = int(item['skipped'])
    return {'passed': tests - failed - skipped, 'failed': failed, 'skipped': skipped}


def frozen_identity():
    roots = (
        (OUT / 'siriusx', OUT / 'releases/v0.1.0-rc.1/RELEASE_IDENTITY.json', 'files_sha256'),
        (OUT / 'releases/v0.1.0-beta.2/revision-5/build-src',
            OUT / 'releases/v0.1.0-beta.2/revision-5/RELEASE_IDENTITY.json', 'source_sha256'),
        (OUT / 'siriusx-beta3', OUT / 'releases/v0.1.0-beta.3/RELEASE_IDENTITY.json', 'source_sha256'),
    )
    result = {}
    for name, (base, identity_path, field) in zip(('rc1', 'beta2', 'beta3'), roots):
        manifest = json.loads(identity_path.read_text(encoding='utf-8'))[field]
        result[name] = {'verified': sum(digest(base / path) == expected for path, expected in manifest.items()),
                        'total': len(manifest)}
    return result


def secret_scan():
    source_files = [path for path in (SOURCE / 'siriusx_beta4').rglob('*')
                    if path.is_file() and path.suffix in {'.py', '.mjs', '.css', '.html'}]
    source_files += [path for path in (GATE).glob('*.log') if path.is_file()]
    if any(pattern.search(path.read_bytes()) for path in source_files for pattern in PATTERNS):
        return False
    for path in DIST.iterdir():
        if path.suffix == '.whl':
            with zipfile.ZipFile(path) as archive:
                if any(pattern.search(archive.read(name)) for name in archive.namelist()
                       if not name.endswith('/') for pattern in PATTERNS):
                    return False
        elif path.name.endswith('.tar.gz'):
            with tarfile.open(path) as archive:
                if any(pattern.search(archive.extractfile(item).read())
                       for item in archive if item.isfile() for pattern in PATTERNS):
                    return False
    return True


def main():
    if GATE.exists() or DIST.exists():
        raise RuntimeError('STAGE10_GATE_ALREADY_EXISTS')
    GATE.mkdir(parents=True)
    DIST.mkdir()
    (GATE / 'temp').mkdir()
    env = os.environ.copy()
    for name in tuple(env):
        if any(part in name.upper() for part in ('API_KEY', 'ACCESS_TOKEN', 'AUTHORIZATION', 'GEMINI_KEY', 'OPENAI_KEY')):
            env.pop(name, None)
    roots = [SOURCE, OUT / 'siriusx-beta3', OUT / 'siriusx-beta2', OUT / 'siriusx',
             OUT / 'siriusx-beta2-dedupe-investigation', ROOT / 'work/beta2-crypto-deps']
    env['PYTHONPATH'] = os.pathsep.join(map(str, roots))
    env['SIRIUSX_PARENT_LEDGER_PATH'] = str(OUT / 'STAGING_BUDGET_LEDGER.json')
    env['PYTHONIOENCODING'] = 'utf-8'
    result = {'version': '0.1.0-beta.4', 'real_provider_calls': 0,
              'python': {}, 'safety': {}, 'frontend': {}, 'checks': {}}
    for project in PROJECTS:
        directory = OUT / project
        tests = 'tests/beta' if project == 'siriusx-beta' else 'tests'
        xml = GATE / f'{project}.xml'
        code = run(f'python-{project}', [sys.executable, '-m', 'pytest', '-q',
            '-p', 'no:cacheprovider', '--basetemp', str(GATE / 'temp' / project),
            '--junitxml', str(xml), tests], cwd=directory, env=env)
        result['python'][project] = {**junit(xml), 'exit': code} if xml.exists() else {'passed': 0, 'failed': 1, 'exit': code}
    for project, selectors in SAFETY.items():
        directory = OUT / project
        xml = GATE / f'safety-{project}.xml'
        code = run(f'safety-{project}', [sys.executable, '-m', 'pytest', '-q',
            '-p', 'no:cacheprovider', '--basetemp', str(GATE / 'temp' / f'safety-{project}'),
            '--junitxml', str(xml), *selectors], cwd=directory, env=env)
        result['safety'][project] = {**junit(xml), 'exit': code} if xml.exists() else {'passed': 0, 'failed': 1, 'exit': code}
    for label, directory, command in FRONTEND:
        code = run(f'frontend-{label}', command, cwd=directory, env=env, timeout=180)
        result['frontend'][label] = {'exit': code}
    result['checks']['mypy'] = run('mypy-beta4', [sys.executable, '-m', 'mypy',
        '--follow-imports=silent', '--ignore-missing-imports', str(SOURCE / 'siriusx_beta4')], env=env) == 0
    result['checks']['ruff'] = run('ruff-beta4', [sys.executable, '-m', 'ruff', 'check',
        str(SOURCE / 'siriusx_beta4'), str(SOURCE / 'tests'), str(SOURCE / 'packaged_smoke.py')], env=env) == 0
    result['checks']['build'] = run('build-beta4', [sys.executable, '-m', 'build',
        '--no-isolation', '--outdir', str(DIST)], cwd=SOURCE, env=env, timeout=180) == 0
    installed = GATE / 'installed'
    installed.mkdir()
    wheels = list(DIST.glob('*.whl'))
    result['checks']['install'] = bool(wheels) and run('install-beta4', [sys.executable,
        '-m', 'pip', 'install', '--no-index', '--no-deps', '--target', str(installed),
        str(wheels[0])], env=env, timeout=180) == 0
    packaged_env = {**env, 'PYTHONPATH': os.pathsep.join(map(str, [installed, *roots[1:]]))}
    result['checks']['packaged_gateway'] = result['checks']['install'] and run(
        'packaged-gateway', [sys.executable, str(SOURCE / 'packaged_smoke.py'), str(installed)],
        env=packaged_env, timeout=180) == 0
    result['frozen_identity'] = frozen_identity()
    result['checks']['secret_scan'] = secret_scan()
    result['python_total'] = {'passed': sum(row['passed'] for row in result['python'].values()),
        'failed': sum(row['failed'] for row in result['python'].values())}
    result['safety_total'] = {'passed': sum(row['passed'] for row in result['safety'].values()),
        'failed': sum(row['failed'] for row in result['safety'].values())}
    result['passed'] = (result['python_total']['failed'] == 0
        and result['safety_total']['failed'] == 0
        and all(row['exit'] == 0 for row in result['python'].values())
        and all(row['exit'] == 0 for row in result['safety'].values())
        and all(row['exit'] == 0 for row in result['frontend'].values())
        and all(result['checks'].values())
        and all(row['verified'] == row['total'] for row in result['frozen_identity'].values()))
    (GATE / 'RESULT.json').write_text(json.dumps(result, indent=2, sort_keys=True) + '\n', encoding='utf-8')
    if result['passed']:
        source_hashes = {str(path.relative_to(SOURCE)).replace('\\', '/'): digest(path)
            for path in SOURCE.rglob('*') if path.is_file() and path.suffix in {'.py', '.mjs', '.css', '.html', '.md', '.toml'}}
        identity = {'version': result['version'], 'kind': 'PRIVATE_USER_BETA_NOT_DEPLOYED',
            'source_sha256': source_hashes,
            'dist_sha256': {path.name: digest(path) for path in DIST.iterdir() if path.is_file()},
            'rc1_beta2_beta3_unchanged': True, 'provider_calls': 0,
            'gate_result_sha256': digest(GATE / 'RESULT.json')}
        (RELEASE / 'RELEASE_IDENTITY.json').write_text(json.dumps(identity, indent=2, sort_keys=True) + '\n', encoding='utf-8')
    print(json.dumps({'stage10_gate': 'PASS' if result['passed'] else 'FAIL',
        'python': result['python_total'], 'safety': result['safety_total'],
        'frontend': result['frontend'], 'checks': result['checks']}), flush=True)
    return 0 if result['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
