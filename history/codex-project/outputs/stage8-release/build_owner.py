"""Build the offline owner-local Beta.2 revision without changing prior releases."""
import json
import re
import shutil
import subprocess
import sys
import tarfile
import zipfile
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'outputs'
SOURCE = OUT / 'siriusx-beta2'
DEST = OUT / 'releases/v0.1.0-beta.2/revision-5'
PRIOR = OUT / 'releases/v0.1.0-beta.2/revision-4/RELEASE_IDENTITY.json'
CORE = OUT / 'releases/v0.1.0-rc.1/RELEASE_IDENTITY.json'


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def save(path, value):
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + '\n', encoding='utf-8')


def main():
    assert not DEST.exists(), 'A release revision is immutable after creation'
    assert PRIOR.is_file() and CORE.is_file()
    DEST.mkdir(parents=True)
    build = DEST / 'build-src'
    for name in ('siriusx_beta2', 'siriusx_beta2_stage7'):
        target = build / name
        target.mkdir(parents=True)
        for path in (SOURCE / name).glob('*.py'):
            shutil.copy2(path, target / path.name)
    shutil.copy2(SOURCE / 'siriusx_beta2/PARENT_LEDGER_PIN.json',
                 build / 'siriusx_beta2/PARENT_LEDGER_PIN.json')
    shutil.copy2(SOURCE / 'siriusx_beta2_stage7/candidate_manifest.json',
                 build / 'siriusx_beta2_stage7/candidate_manifest.json')
    dashboard = build / 'siriusx_beta2/beta_dashboard'
    dashboard.mkdir()
    for path in (SOURCE / 'beta_dashboard').iterdir():
        if path.is_file() and path.suffix in {'.html', '.mjs', '.css'}:
            shutil.copy2(path, dashboard / path.name)
    (build / 'README.md').write_text(
        '# SiriusX Prism Beta.2 owner-local build\n\n'
        'Closed synthetic cases SYN-02/03/05/06/08/09 only. Offline-built; '
        'no provider requests or deployment during packaging. Frozen RC1 is an '
        'external dependency. Fresh rotated provider credentials, retained '
        'state/ledger and explicit local operator controls are required.\n',
        encoding='utf-8')
    (build / 'pyproject.toml').write_text('''[build-system]
requires = ["setuptools==82.0.1", "wheel==0.46.3"]
build-backend = "setuptools.build_meta"

[project]
name = "siriusx-prism-beta2-overlay"
version = "0.1.0b2"
description = "SiriusX Prism qualified owner-local Beta.2 gateway"
readme = "README.md"
requires-python = ">=3.12"
dependencies = ["siriusx-optimizer==0.1.0rc1", "fastapi>=0.115,<1", "httpx>=0.28,<1", "uvicorn>=0.34,<1", "cryptography==50.0.1"]

[project.scripts]
siriusx-prism-beta2 = "siriusx_beta2.cli:main"

[tool.setuptools.package-data]
siriusx_beta2 = ["PARENT_LEDGER_PIN.json", "beta_dashboard/*"]
siriusx_beta2_stage7 = ["candidate_manifest.json"]

[tool.setuptools.packages.find]
include = ["siriusx_beta2", "siriusx_beta2_stage7"]
''', encoding='utf-8')
    archive = DEST / 'siriusx-prism-0.1.0-beta.2-owner-source.zip'
    source_hashes = {}
    with zipfile.ZipFile(archive, 'w', zipfile.ZIP_DEFLATED) as z:
        for path in sorted(build.rglob('*')):
            if path.is_file():
                name = path.relative_to(build).as_posix()
                z.write(path, name)
                source_hashes[name] = digest(path)
    command = [sys.executable, '-m', 'build', '--wheel', '--sdist',
               '--no-isolation', '--outdir', str(DEST / 'dist'), str(build)]
    result = subprocess.run(command, capture_output=True, text=True, timeout=120,
                            check=False)
    (DEST / 'BUILD_LOG.txt').write_text(result.stdout + result.stderr, encoding='utf-8')
    if result.returncode:
        raise RuntimeError('OFFLINE_PACKAGE_BUILD_FAILED')
    wheel = next((DEST / 'dist').glob('*.whl'))
    sdist = next((DEST / 'dist').glob('*.tar.gz'))
    with zipfile.ZipFile(wheel) as z:
        assert z.testzip() is None
        names = set(z.namelist())
        assert {'siriusx_beta2/qualified_service.py',
                'siriusx_beta2_stage7/live_worker.py',
                'siriusx_beta2/PARENT_LEDGER_PIN.json',
                'siriusx_beta2_stage7/candidate_manifest.json',
                'siriusx_beta2/beta_dashboard/index.html'} <= names
    with tarfile.open(sdist, 'r:gz') as z:
        assert any(x.endswith('/siriusx_beta2/qualified_service.py') for x in z.getnames())
    with zipfile.ZipFile(archive) as z:
        assert z.testzip() is None
        assert not any(re.search(rb'AQ\.[A-Za-z0-9_-]{30,}', z.read(name))
                       for name in z.namelist())
    core = json.loads(CORE.read_text(encoding='utf-8'))
    identity = {
        'version': '0.1.0-beta.2', 'offline_revision': 5,
        'revision_identifier': 'revision-5',
        'created_utc': datetime.now(timezone.utc).isoformat(),
        'kind': 'OWNER_LOCAL_GATEWAY_BUILD_NOT_DEPLOYED',
        'prior_release_identity_sha256': digest(PRIOR),
        'frozen_core_image_id': core['container_image_digest'],
        'frozen_rc1_changed': False,
        'stage7': 'COMPLETE', 'optimized_private_beta': 'PASSED',
        'operational_gateway_deduplication_integrated': True,
        'qualified_ready_workers_at_startup': 2,
        'provider_calls_for_build': 0, 'deployment_approved': False,
        'credential_rotation_owner_confirmed': True,
        'optimizer_version': '0.1.0-beta.2',
        'policy_version': 'beta2-qualified-r4',
        'policy_sha256': sha256(''.join(source_hashes[name] for name in (
            'siriusx_beta2/config.py',
            'siriusx_beta2_stage7/live_policy.py',
            'siriusx_beta2_stage7/economics_correction.py',
            'siriusx_beta2_stage7/prism_gemini38_profile.py',
        )).encode()).hexdigest(),
        'source_sha256': source_hashes, 'source_zip_sha256': digest(archive),
        'wheel_sha256': digest(wheel), 'sdist_sha256': digest(sdist),
    }
    save(DEST / 'RELEASE_IDENTITY.json', identity)
    print(json.dumps({'revision': 5, 'source_files': len(source_hashes),
                      'wheel': str(wheel), 'sdist': str(sdist), 'provider_calls': 0}))


if __name__ == '__main__':
    main()
