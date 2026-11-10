"""Key-free release integrity, secret scan, and portable EXE ZIP."""
import hashlib
import json
import re
import shutil
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RELEASE = ROOT / 'outputs/releases/v0.1.0-beta.9'
APP = RELEASE / 'app/SiriusXPrism'
EXE = APP / 'SiriusXPrism.exe'
ZIP = RELEASE / 'SiriusXPrism-0.1.0-beta.9-win64.zip'
PATTERNS = (re.compile(rb'AQ\.[A-Za-z0-9_-]{30,}'),
    re.compile(rb'sk[_-][A-Za-z0-9_-]{30,}'),
    re.compile(rb'Bearer\s+[A-Za-z0-9._-]{36,}', re.I),
    re.compile(rb'-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----'))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    smoke_path = ROOT / 'outputs/stage9-owner-live-beta5/BETA9_OWNER_SMOKE_RESULT.json'
    smoke = json.loads(smoke_path.read_text(encoding='utf-8'))
    if (smoke.get('status') != 'PASS' or smoke.get('secret_scan') != 'PASS'
            or smoke.get('provider_status') != 200
            or smoke.get('new_generation_calls') != 1
            or smoke.get('retries') != 0):
        raise RuntimeError('LIVE_OWNER_SMOKE_NOT_VERIFIED')
    shutil.copyfile(ROOT / 'outputs/siriusx-beta9/START_HERE.txt',
                    APP / 'START_HERE.txt')
    required = [EXE, APP / '_internal/seed-state/spend.sqlite3',
        APP / '_internal/seed-state/auth-verifiers.json',
        APP / '_internal/STAGING_BUDGET_LEDGER.json',
        APP / '_internal/siriusx_beta2/PARENT_LEDGER_PIN.json',
        APP / '_internal/siriusx_beta5/dashboard/index.html']
    if not all(path.is_file() for path in required):
        raise RuntimeError('RELEASE_FILE_MISSING')
    prior = ROOT / 'outputs/releases/v0.1.0-beta.8/RELEASE_IDENTITY.json'
    identity = json.loads(prior.read_text(encoding='utf-8'))
    frozen = ROOT / 'outputs/siriusx-beta8'
    if any(digest(frozen / name) != expected
           for name, expected in identity['source_sha256'].items()):
        raise RuntimeError('BETA8_SOURCE_CHANGED')
    files = sorted(path for path in APP.rglob('*') if path.is_file())
    text_extensions = {'.json', '.jsonl', '.html', '.js', '.mjs', '.css',
                       '.txt', '.md', '.py', '.toml', '.pem'}
    for path in (item for item in files if item.suffix.lower() in text_extensions):
        contents = path.read_bytes()
        for index, pattern in enumerate(PATTERNS):
            if pattern.search(contents):
                raise RuntimeError('SECRET_PATTERN_DETECTED:' +
                    path.relative_to(APP).as_posix() + ':' + str(index))
    source = ROOT / 'outputs/siriusx-beta9'
    code = [source / 'desktop.py', source / 'README.md', source / 'pyproject.toml',
        *sorted((source / 'siriusx_beta9').glob('*.py'))]
    for path in code:
        contents = path.read_bytes()
        for index, pattern in enumerate(PATTERNS):
            if pattern.search(contents):
                raise RuntimeError('SECRET_PATTERN_DETECTED:' + path.name + ':' + str(index))
    with zipfile.ZipFile(ZIP, 'w', compression=zipfile.ZIP_DEFLATED,
                         compresslevel=6) as archive:
        for path in files:
            archive.write(path, 'SiriusXPrism/' + path.relative_to(APP).as_posix())
    report = {'version': '0.1.0-beta.9', 'exe_sha256': digest(EXE),
        'zip_sha256': digest(ZIP), 'files': len(files), 'secret_scan': 'PASS',
        'beta8_source_unchanged': True, 'provider_calls_during_build': 0,
        'live_beta9_smoke': 'PASS',
        'live_beta9_smoke_sha256': digest(smoke_path)}
    (RELEASE / 'VERIFICATION.json').write_text(json.dumps(report, indent=2,
        sort_keys=True) + '\n', encoding='utf-8')
    print(json.dumps({'version': report['version'], 'files': len(files),
        'secret_scan': report['secret_scan'], 'zip_bytes': ZIP.stat().st_size,
        'beta8_source_unchanged': True}, sort_keys=True), flush=True)


if __name__ == '__main__':
    main()
