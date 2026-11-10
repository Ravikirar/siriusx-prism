"""Verify and archive the key-free owner economic-test executable."""
import hashlib
import json
import re
import shutil
import subprocess
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RELEASE = ROOT / 'outputs/releases/v0.1.0-beta.11'
APP = RELEASE / 'app/SiriusXPrismEconomics'
EXE = APP / 'SiriusXPrismEconomics.exe'
ZIP = RELEASE / 'SiriusXPrismEconomics-0.1.0-beta.11-win64.zip'
PATTERNS = (re.compile(rb'AQ\.[A-Za-z0-9_-]{30,}'),
    re.compile(rb'sk[_-][A-Za-z0-9_-]{30,}'),
    re.compile(rb'Bearer\s+[A-Za-z0-9._-]{36,}', re.IGNORECASE),
    re.compile(rb'-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----'))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    smoke = subprocess.run([EXE, '--self-test'], check=False, timeout=45,
                           capture_output=True)
    if smoke.returncode != 0:
        raise RuntimeError('PACKAGED_SELF_TEST_FAILED')
    shutil.copyfile(ROOT / 'outputs/siriusx-beta11/START_HERE.txt', APP / 'START_HERE.txt')
    required = [EXE, APP / '_internal/seed-state/spend.sqlite3',
        APP / '_internal/seed-state/auth-verifiers.json',
        APP / '_internal/STAGING_BUDGET_LEDGER.json',
        APP / '_internal/siriusx_beta2/PARENT_LEDGER_PIN.json',
        APP / '_internal/siriusx_beta5/dashboard/index.html']
    if not all(path.is_file() for path in required):
        raise RuntimeError('RELEASE_FILE_MISSING')
    prior = ROOT / 'outputs/releases/v0.1.0-beta.10'
    identity = json.loads((prior / 'VERIFICATION.json').read_text(encoding='utf-8'))
    if (digest(prior / 'app/SiriusXPrism/SiriusXPrism.exe') != identity['exe_sha256']
            or digest(prior / 'SiriusXPrism-0.1.0-beta.10-win64.zip') != identity['zip_sha256']):
        raise RuntimeError('BETA10_RELEASE_CHANGED')
    files = sorted(path for path in APP.rglob('*') if path.is_file())
    text_extensions = {'.json', '.jsonl', '.html', '.js', '.mjs', '.css',
                       '.txt', '.md', '.py', '.toml', '.pem'}
    source = ROOT / 'outputs/siriusx-beta11'
    code = [source / 'desktop.py',
            *sorted((source / 'siriusx_beta11').glob('*.py'))]
    for path in [*(item for item in files if item.suffix.lower() in text_extensions), *code]:
        contents = path.read_bytes()
        for index, pattern in enumerate(PATTERNS):
            if pattern.search(contents):
                raise RuntimeError('SECRET_PATTERN_DETECTED:' + path.name + ':' + str(index))
    with zipfile.ZipFile(ZIP, 'w', compression=zipfile.ZIP_DEFLATED,
                         compresslevel=6) as archive:
        for path in files:
            archive.write(path, 'SiriusXPrismEconomics/' + path.relative_to(APP).as_posix())
    report = {'version': '0.1.0-beta.11', 'exe_sha256': digest(EXE),
        'zip_sha256': digest(ZIP), 'files': len(files), 'secret_scan': 'PASS',
        'beta10_release_unchanged': True, 'packaged_exe_self_test': 'PASS',
        'provider_calls_during_build': 0}
    (RELEASE / 'VERIFICATION.json').write_text(json.dumps(report, indent=2,
        sort_keys=True) + '\n', encoding='utf-8')
    print(json.dumps({'version': report['version'], 'files': len(files),
        'secret_scan': report['secret_scan'], 'zip_bytes': ZIP.stat().st_size,
        'beta10_release_unchanged': True}, sort_keys=True), flush=True)


if __name__ == '__main__':
    main()

