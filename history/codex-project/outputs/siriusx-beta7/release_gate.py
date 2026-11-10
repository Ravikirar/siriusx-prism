"""Offline Beta.7 source pin and credential-pattern gate."""
import hashlib
import json
import re
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / 'outputs/siriusx-beta7'
RELEASE = ROOT / 'outputs/releases/v0.1.0-beta.7'
PATTERNS = (
    re.compile(rb'AQ\.[A-Za-z0-9_-]{30,}'),
    re.compile(rb'AIza[0-9A-Za-z_-]{30,}'),
    re.compile(rb'sk[_-][0-9A-Za-z_-]{30,}'),
    re.compile(rb'Bearer\s+[0-9A-Za-z._-]{36,}', re.IGNORECASE),
    re.compile(rb'-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----'),
)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run():
    prior = json.loads((ROOT / 'outputs/releases/v0.1.0-beta.6/RELEASE_IDENTITY.json').read_text())
    pinned = all(digest(ROOT / 'outputs/siriusx-beta6' / name) == expected
                 for name, expected in prior['source_sha256'].items())
    sources = [SOURCE / name for name in ('pyproject.toml', 'README.md',
        'packaged_smoke.py', 'release_gate.py')]
    sources += sorted((SOURCE / 'siriusx_beta7').glob('*.py'))
    sources += sorted((SOURCE / 'tests').glob('*.py'))
    wheel = next((RELEASE / 'dist').glob('*.whl'))
    clean = all(not pattern.search(path.read_bytes()) for path in sources for pattern in PATTERNS)
    with zipfile.ZipFile(wheel) as archive:
        package_match = all(archive.read('siriusx_beta7/' + path.name) == path.read_bytes()
            for path in (SOURCE / 'siriusx_beta7').glob('*.py'))
        clean = clean and all(not pattern.search(archive.read(name))
            for name in archive.namelist() if not name.endswith('/') for pattern in PATTERNS)
    outcome = {'version': '0.1.0-beta.7', 'beta6_source_unchanged': pinned,
        'packaged_source_match': package_match,
        'secret_scan': 'PASS' if clean else 'FAIL', 'provider_calls_during_release_gate': 0,
        'packaged_wheel': wheel.name, 'ready': pinned and clean and package_match}
    (RELEASE / 'RELEASE_GATE.json').write_text(json.dumps(outcome, indent=2,
        sort_keys=True) + '\n', encoding='utf-8')
    if outcome['ready']:
        identity = {'version': '0.1.0-beta.7', 'base_version': '0.1.0-beta.6',
            'kind': 'OWNER_UPSTREAM_PHASE_TIMEOUT_PRIVATE_BETA',
            'source_sha256': {str(path.relative_to(SOURCE)).replace('\\', '/'): digest(path)
                              for path in sources},
            'wheel_sha256': digest(wheel), 'beta6_source_unchanged': True,
            'provider_calls_during_release_gate': 0}
        (RELEASE / 'RELEASE_IDENTITY.json').write_text(json.dumps(identity,
            indent=2, sort_keys=True) + '\n', encoding='utf-8')
    print(json.dumps(outcome, sort_keys=True))
    return 0 if outcome['ready'] else 1


if __name__ == '__main__':
    raise SystemExit(run())
