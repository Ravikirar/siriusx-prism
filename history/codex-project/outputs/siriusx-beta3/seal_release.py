"""Seal the offline owner gateway artifacts after the completed release gate."""
import hashlib
import json
import zipfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'outputs'
SOURCE = OUT / 'siriusx-beta3'
RELEASE = OUT / 'releases/v0.1.0-beta.3'


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    gate = json.loads((RELEASE / 'gate-complete/RESULT_FINAL.json').read_text(encoding='utf-8'))
    if not gate['passed'] or gate['provider_calls'] != 0:
        raise ValueError('BETA3_GATE_NOT_PASSED')
    wheel = RELEASE / 'dist/siriusx_prism_beta3_overlay-0.1.0b3-py3-none-any.whl'
    sdist = RELEASE / 'dist/siriusx_prism_beta3_overlay-0.1.0b3.tar.gz'
    if not wheel.is_file() or not sdist.is_file():
        raise ValueError('BETA3_ARTIFACT_MISSING')
    source_files = [SOURCE / 'README.md', SOURCE / 'MANIFEST.in', SOURCE / 'pyproject.toml']
    source_files.extend(sorted((SOURCE / 'siriusx_beta3').rglob('*')))
    source_files = [path for path in source_files if path.is_file() and path.suffix in
                    {'.py', '.md', '.toml', '.in', '.html', '.css', '.mjs'}]
    with zipfile.ZipFile(wheel) as archive:
        for path in source_files:
            if 'siriusx_beta3' not in path.parts:
                continue
            name = path.relative_to(SOURCE).as_posix()
            if archive.read(name) != path.read_bytes():
                raise ValueError('BETA3_WHEEL_SOURCE_MISMATCH')
    identity = {
        'version': '0.1.0-beta.3', 'kind': 'OWNER_LOCAL_GATEWAY_NOT_DEPLOYED',
        'created_utc': datetime.now(timezone.utc).isoformat(),
        'wheel_sha256': sha(wheel), 'sdist_sha256': sha(sdist),
        'source_sha256': {path.relative_to(SOURCE).as_posix(): sha(path) for path in source_files},
        'release_gate_sha256': sha(RELEASE / 'gate-complete/RESULT_FINAL.json'),
        'python_passed': gate['python_total']['passed'],
        'python_failed': gate['python_total']['failed'],
        'safety_passed': gate['safety_total']['passed'],
        'frontend_passed': gate['frontend_total'],
        'mypy_passed': gate['mypy'], 'ruff_passed': gate['ruff'],
        'secret_scan_passed': gate['secret_scan'],
        'packaged_smoke_passed': gate['packaged_smoke'],
        'rc1_unchanged': gate['identity']['rc1_unchanged'],
        'beta2_unchanged': gate['identity']['beta2_unchanged'],
        'provider_calls': 0, 'live_dispatch_default': 'OFF',
        'public_deployment': False,
        'endpoint': 'http://127.0.0.1:8192/v1/chat/completions',
    }
    (RELEASE / 'RELEASE_IDENTITY.json').write_text(json.dumps(identity, indent=2, sort_keys=True) + '\n',
                                                    encoding='utf-8')
    print(json.dumps({'version': identity['version'], 'wheel_sha256': identity['wheel_sha256'],
                      'gate': 'PASS'}))


if __name__ == '__main__':
    main()
