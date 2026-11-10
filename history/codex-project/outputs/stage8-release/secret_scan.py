"""Offline release-scope secret scan; never display matching bytes."""
from __future__ import annotations

import re
import sys
import tarfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2] / 'outputs'
SOURCE = ROOT / 'siriusx-beta2'
RELEASE = ROOT / 'releases/v0.1.0-beta.2/revision-5'
TEXT_EXTENSIONS = {'.py', '.json', '.toml', '.md', '.txt', '.mjs', '.css',
                   '.html', '.yaml', '.yml', '.ini', '.cfg', '.ps1', '.cmd'}
PATTERNS = (
    re.compile(rb'AQ\.[A-Za-z0-9_-]{30,}'),
    re.compile(rb'AIza[0-9A-Za-z_-]{30,}'),
    re.compile(rb'sk[_-][0-9A-Za-z_-]{30,}'),
    re.compile(rb'Bearer\s+[0-9A-Za-z._-]{36,}', re.IGNORECASE),
    re.compile(rb'-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----'),
)


def suspicious(name: str, data: bytes) -> bool:
    path = Path(name)
    if (path.name == '.env' or path.name.startswith('.env.')) and path.name != '.env.example':
        return True
    return any(pattern.search(data) is not None for pattern in PATTERNS)


def check_files() -> bool:
    roots = (SOURCE / 'siriusx_beta2', SOURCE / 'siriusx_beta2_stage7',
             SOURCE / 'beta_dashboard')
    for root in roots:
        for path in root.rglob('*'):
            if (path.is_file() and (path.suffix in TEXT_EXTENSIONS or path.name.startswith('.env'))
                    and suspicious(path.name, path.read_bytes())):
                return False
    for root in (ROOT / 'stage8-release', ROOT / 'releases/v0.1.0-beta.2/revision-3'):
        for path in root.iterdir():
            if (path.is_file() and path.suffix in {'.md', '.json', '.txt'}
                    and suspicious(path.name, path.read_bytes())):
                return False
    gate = ROOT / 'stage8-release/final-gate-20260929-final'
    for path in gate.rglob('*'):
        if (path.is_file() and path.suffix in {'.log', '.json', '.xml', '.txt', '.md'}
                and suspicious(path.name, path.read_bytes())):
            return False
    return not suspicious('build_owner.py', (ROOT / 'stage8-release/build_owner.py').read_bytes())


def check_artifacts() -> bool:
    if not RELEASE.exists():
        return True
    for path in RELEASE.rglob('*'):
        if not path.is_file():
            continue
        if path.suffix in TEXT_EXTENSIONS and suspicious(path.name, path.read_bytes()):
            return False
        if path.suffix in {'.zip', '.whl'}:
            with zipfile.ZipFile(path) as archive:
                for name in archive.namelist():
                    if not name.endswith('/') and suspicious(name, archive.read(name)):
                        return False
        if path.name.endswith('.tar.gz'):
            with tarfile.open(path, 'r:gz') as archive:
                for member in archive:
                    stream = archive.extractfile(member) if member.isfile() else None
                    if stream is not None and suspicious(member.name, stream.read()):
                        return False
    return True


def main() -> int:
    passed = check_files() and check_artifacts()
    print('SECRET SCAN PASS' if passed else 'SECRET SCAN FAIL')
    return 0 if passed else 1


if __name__ == '__main__':
    sys.exit(main())
