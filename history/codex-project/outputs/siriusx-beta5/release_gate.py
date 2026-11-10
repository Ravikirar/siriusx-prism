"""One targeted offline gate for the Stage 11 free invited-user package."""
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
SOURCE = OUT / 'siriusx-beta5'
RELEASE = OUT / 'releases/v0.1.0-beta.5'
GATE = RELEASE / 'gate'
DIST = RELEASE / 'dist-final'
INSTALLED = GATE / 'installed'
PATTERNS = (
    re.compile(rb'AQ\.[A-Za-z0-9_-]{30,}'),
    re.compile(rb'AIza[0-9A-Za-z_-]{30,}'),
    re.compile(rb'sk[_-][0-9A-Za-z_-]{30,}'),
    re.compile(rb'Bearer\s+[0-9A-Za-z._-]{36,}', re.I),
    re.compile(rb'-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----'),
)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run(label, command, *, cwd=ROOT, env=None):
    result = subprocess.run(command, cwd=cwd, env=env, capture_output=True,
        text=True, encoding='utf-8', errors='replace', timeout=240, check=False)
    (GATE / f'{label}.log').write_text(result.stdout + result.stderr, encoding='utf-8')
    print(json.dumps({'check': label, 'exit': result.returncode}), flush=True)
    return result.returncode


def junit(path):
    suite = next(ElementTree.parse(path).getroot().iter('testsuite')).attrib
    return {'passed': int(suite['tests']) - int(suite['failures']) -
        int(suite['errors']) - int(suite['skipped']),
        'failed': int(suite['failures']) + int(suite['errors'])}


def source_files():
    paths = list(SOURCE.glob('*.py')) + list(SOURCE.glob('*.md')) + list(SOURCE.glob('*.toml'))
    for directory in (SOURCE / 'siriusx_beta5', SOURCE / 'tests'):
        paths.extend(path for path in directory.rglob('*') if path.is_file() and
                     path.suffix in {'.py', '.mjs', '.css', '.html'})
    return paths


def secret_scan():
    paths = source_files()
    paths += list(GATE.glob('*.log'))
    if any(pattern.search(path.read_bytes()) for path in paths for pattern in PATTERNS):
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


def beta4_unchanged():
    identity = json.loads((OUT / 'releases/v0.1.0-beta.4/RELEASE_IDENTITY.json').read_text())
    return all(digest(OUT / 'siriusx-beta4' / name) == expected
               for name, expected in identity['source_sha256'].items())


def main():
    if GATE.exists() or DIST.exists():
        raise RuntimeError('STAGE11_GATE_ALREADY_EXISTS')
    GATE.mkdir(parents=True)
    DIST.mkdir()
    env = os.environ.copy()
    for name in tuple(env):
        if any(part in name.upper() for part in ('API_KEY', 'ACCESS_TOKEN', 'AUTHORIZATION',
                                                'GEMINI_KEY', 'OPENAI_KEY')):
            env.pop(name, None)
    roots = [SOURCE, OUT / 'siriusx-beta4', OUT / 'siriusx-beta3',
             OUT / 'siriusx-beta2', OUT / 'siriusx']
    env['PYTHONPATH'] = os.pathsep.join(map(str, roots))
    env['SIRIUSX_PARENT_LEDGER_PATH'] = str(OUT / 'STAGING_BUDGET_LEDGER.json')
    env['PYTHONIOENCODING'] = 'utf-8'
    tests = run('targeted-python', [sys.executable, '-m', 'pytest', '-q',
        '-p', 'no:cacheprovider', '--basetemp', str(GATE / 'temp'),
        '--junitxml', str(GATE / 'targeted.xml'),
        str(OUT / 'siriusx-beta4/tests/test_private_beta.py'),
        str(SOURCE / 'tests/test_free_beta.py')], env=env)
    frontend = run('frontend', ['node', '--test', 'tests/dashboard.test.mjs'],
                   cwd=SOURCE, env=env)
    ruff = run('ruff', [sys.executable, '-m', 'ruff', 'check',
        str(SOURCE / 'siriusx_beta5'), str(SOURCE / 'tests'),
        str(SOURCE / 'packaged_smoke.py')], env=env)
    mypy = run('mypy', [sys.executable, '-m', 'mypy', '--follow-imports=silent',
        '--ignore-missing-imports', str(SOURCE / 'siriusx_beta5')], env=env)
    build = run('build', [sys.executable, '-m', 'build', '--no-isolation',
        '--outdir', str(DIST)], cwd=SOURCE, env=env)
    wheels = list(DIST.glob('*.whl'))
    install = (run('install', [sys.executable, '-m', 'pip', 'install', '--no-index',
        '--no-deps', '--target', str(INSTALLED), str(wheels[0])], env=env)
        if build == 0 and len(wheels) == 1 else 1)
    packaged_env = {**env, 'PYTHONPATH': os.pathsep.join(map(str, [INSTALLED, *roots[1:]]))}
    packaged = (run('packaged', [sys.executable, str(SOURCE / 'packaged_smoke.py'),
        str(INSTALLED)], env=packaged_env) if install == 0 else 1)
    secret = secret_scan() if build == 0 else False
    pinned = beta4_unchanged()
    counts = junit(GATE / 'targeted.xml') if tests == 0 else {'passed': 0, 'failed': 1}
    result = {'version': '0.1.0-beta.5', 'provider_calls': 0,
        'targeted_python': counts, 'frontend_failed': frontend != 0,
        'mypy_errors': mypy != 0, 'ruff_findings': ruff != 0,
        'build': build == 0, 'install': install == 0, 'packaged_gateway': packaged == 0,
        'secret_scan': secret, 'beta4_unchanged': pinned,
        'stage9_live_smoke': 'PROVIDER_BLOCKED', 'paid_billing': 'DISABLED'}
    result['passed'] = (tests == frontend == ruff == mypy == build == install == packaged == 0
                        and counts['failed'] == 0 and secret and pinned)
    (GATE / 'RESULT.json').write_text(json.dumps(result, indent=2, sort_keys=True) + '\n',
                                     encoding='utf-8')
    if result['passed']:
        names = source_files()
        identity = {'version': '0.1.0-beta.5', 'kind': 'FREE_PRIVATE_BETA_NOT_DEPLOYED',
            'source_sha256': {str(path.relative_to(SOURCE)).replace('\\', '/'): digest(path)
                              for path in names},
            'dist_sha256': {path.name: digest(path) for path in DIST.iterdir() if path.is_file()},
            'beta4_unchanged': True, 'provider_calls': 0,
            'gate_result_sha256': digest(GATE / 'RESULT.json')}
        (RELEASE / 'RELEASE_IDENTITY.json').write_text(
            json.dumps(identity, indent=2, sort_keys=True) + '\n', encoding='utf-8')
    print(json.dumps({'gate': 'PASS' if result['passed'] else 'FAIL', **result}), flush=True)
    return 0 if result['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
