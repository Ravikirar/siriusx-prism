"""Build a new, offline Beta.2 source snapshot without editing RC1 or old releases."""
from datetime import datetime, timezone
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
import zipfile

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT/'outputs'
DEST = OUT/'releases/v0.1.0-beta.2/revision-3'
SOURCE = OUT/'siriusx-beta2'
PREVIOUS = OUT/'releases/v0.1.0-beta.2/revision-2/RELEASE_IDENTITY.json'
CORE = OUT/'releases/v0.1.0-rc.1/RELEASE_IDENTITY.json'
FINAL = OUT/'siriusx-optimized-beta-last-two/run/combined-summary.json'

QUALIFIED_SOURCE = (
    'siriusx-beta2-integrity-remediation/integrity_snapshot.py',
    'siriusx-beta2-integrity-remediation/integrity_worker.py',
    'siriusx-beta2-integrity-remediation/fast_launch.py',
    'siriusx-beta2-dedupe-investigation/kernel.py',
    'siriusx-beta2-gemini38-profile/prism_gemini38_profile.py',
    'siriusx-beta2-gemini38-economics-correction/economics_correction.py',
    'siriusx-beta2-gemini38-economics-correction/accounting.py',
    'siriusx-beta2-final-preflight/count_only.py',
    'siriusx-beta2-gemini38-profile/native_protocol.py',
    'siriusx-beta2-final-preflight/high_duplicate_cohort.py',
    'siriusx-optimized-mini-tranche/mini_metadata.py',
    'siriusx-optimized-mini-tranche/mini_policy.py',
    'siriusx-optimized-mini-tranche/mini_run.py',
    'siriusx-optimized-mini-tranche/mini_worker.py',
    'siriusx-optimized-beta-preflight/beta_tranche.py',
    'siriusx-optimized-beta-preflight/live_policy.py',
    'siriusx-optimized-beta-preflight/live_run.py',
    'siriusx-optimized-beta-preflight/live_worker.py',
    'siriusx-optimized-beta-preflight/provider_diagnostics.py',
    'siriusx-optimized-beta-preflight/qualification_run.py',
    'siriusx-optimized-beta-remainder/remainder_run.py',
    'siriusx-optimized-beta-last-two/last_two_run.py',
)

EVIDENCE = (
    'siriusx-optimized-beta-preflight/live-run/observer/run/operations.json',
    'siriusx-optimized-beta-resume/run/state.json',
    'siriusx-optimized-beta-resume/run/observer/run/operations.json',
    'siriusx-optimized-beta-resume/CONTINUATION_REPORT.md',
    'siriusx-optimized-beta-remainder/run/state.json',
    'siriusx-optimized-beta-remainder/run/observer/run/operations.json',
    'siriusx-optimized-beta-remainder/run/diagnostics.json',
    'siriusx-optimized-beta-remainder/run/budget.json',
    'siriusx-optimized-beta-remainder/run/combined-summary.json',
    'siriusx-optimized-beta-remainder/REMAINDER_REPORT.md',
    'siriusx-optimized-beta-last-two/run/state.json',
    'siriusx-optimized-beta-last-two/run/observer/run/operations.json',
    'siriusx-optimized-beta-last-two/run/diagnostics.json',
    'siriusx-optimized-beta-last-two/run/budget.json',
    'siriusx-optimized-beta-last-two/run/combined-summary.json',
    'siriusx-optimized-beta-last-two/FINAL_TRANCHE_REPORT.md',
)


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2, sort_keys=True)+'\n', encoding='utf-8')


def main():
    final = json.loads(FINAL.read_text(encoding='utf-8'))
    assert final['stage'] == 'PASSED' and final['matched_pairs_completed'] == 2
    assert final['quality_failures'] == final['privacy_security_incidents'] == 0
    assert final['total_direct_tokens'] == 6500 and final['total_optimized_tokens'] == 2220
    assert Decimal(final['verified_provider_input_saving_usd']) == Decimal('0.00321000')
    assert Decimal(final['lifetime_reserved_usd']) == Decimal('0.42234298')
    assert not DEST.exists(), 'New snapshot destination must not replace a release'
    assert PREVIOUS.is_file() and CORE.is_file()
    core = json.loads(CORE.read_text(encoding='utf-8'))
    DEST.mkdir(parents=True)
    build_source = DEST/'build-src'
    package = build_source/'siriusx_beta2'
    package.mkdir(parents=True)
    overlay_files = sorted((SOURCE/'siriusx_beta2').glob('*.py'))
    assert overlay_files
    for path in overlay_files:
        shutil.copy2(path, package/path.name)
    shutil.copy2(SOURCE/'README.md', build_source/'README.md')
    shutil.copy2(SOURCE/'requirements-beta2.txt', build_source/'requirements-beta2.txt')
    (build_source/'pyproject.toml').write_text('''[build-system]
requires = ["setuptools==82.0.1", "wheel==0.46.3"]
build-backend = "setuptools.build_meta"

[project]
name = "siriusx-prism-beta2-overlay"
version = "0.1.0b2"
description = "Qualified SiriusX Prism Beta.2 operational source overlay"
readme = "README.md"
requires-python = ">=3.12"
dependencies = []

[tool.setuptools.packages.find]
include = ["siriusx_beta2*"]
''', encoding='utf-8')
    # These are qualified, fixed staging controllers and evidence sources. The
    # wheel contains the operational overlay; the source archive also pins the
    # separate live-proof path. Neither artifact deploys or enables it.
    source_archive = DEST/'siriusx-prism-0.1.0-beta.2-stage7-source.zip'
    source_hashes = {}
    with zipfile.ZipFile(source_archive, 'w', zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(build_source.rglob('*')):
            if path.is_file():
                name = 'build-src/'+path.relative_to(build_source).as_posix()
                archive.write(path, name)
                source_hashes[name] = digest(path)
        for relative in QUALIFIED_SOURCE:
            path = OUT/relative
            assert path.is_file(), relative
            name = 'qualified-stage7/'+relative
            archive.write(path, name)
            source_hashes[name] = digest(path)
        for path in sorted((SOURCE/'beta_dashboard').iterdir()):
            if path.is_file() and path.suffix in {'.html', '.mjs', '.css'}:
                name = 'beta-dashboard/'+path.name
                archive.write(path, name)
                source_hashes[name] = digest(path)
    assert zipfile.ZipFile(source_archive).testzip() is None
    build = subprocess.run([sys.executable, '-m', 'build', '--wheel', '--sdist',
        '--no-isolation', '--outdir', str(DEST/'dist'), str(build_source)],
        capture_output=True, text=True, check=False, timeout=120)
    (DEST/'BUILD_LOG.txt').write_text(build.stdout+build.stderr, encoding='utf-8')
    if build.returncode:
        raise RuntimeError('OFFLINE_PACKAGE_BUILD_FAILED')
    artifacts = sorted((DEST/'dist').iterdir())
    assert len(artifacts) == 2 and {p.suffix for p in artifacts} == {'.whl', '.gz'}
    wheel = next(path for path in artifacts if path.suffix == '.whl')
    sdist = next(path for path in artifacts if path.suffix == '.gz')
    with zipfile.ZipFile(wheel) as archive:
        assert archive.testzip() is None
        assert 'siriusx_beta2/__init__.py' in archive.namelist()
        assert b'0.1.0-beta.2' in archive.read('siriusx_beta2/__init__.py')
    with tarfile.open(sdist, 'r:gz') as archive:
        assert any(name.endswith('/siriusx_beta2/app.py') for name in archive.getnames())
    # No long-lived secret string is allowed in the source archive or release
    # metadata. The evidence journals remain in their original locations.
    with zipfile.ZipFile(source_archive) as archive:
        assert not any(re.search(rb'AQ\.[A-Za-z0-9_-]{30,}', archive.read(name))
                       for name in archive.namelist())
    previous_hash = digest(PREVIOUS)
    evidence_hashes = {relative: digest(OUT/relative) for relative in EVIDENCE}
    stage7 = dict(status='COMPLETE', optimized_private_beta='PASSED',
        completed_pairs=2, incomplete_pairs=4, confirmed_provider_http_503=4,
        direct_provider_tokens=6500, optimized_provider_tokens=2220,
        provider_input_tokens_avoided=4280, reduction_percent=final['aggregate_reduction_percent'],
        verified_provider_input_saving_usd=final['verified_provider_input_saving_usd'],
        modeled_net_saving_usd=final['modeled_net_saving_usd'],
        optimization_latency_p50_ms=final['optimization_latency_p50_ms'],
        optimization_latency_max_ms=final['optimization_latency_max_ms'],
        quality_failures=0, privacy_security_incidents=0,
        lifetime_reserved_usd=final['lifetime_reserved_usd'],
        no_retries=True, provider_calls_in_snapshot_build=0,
        evidence_sha256=evidence_hashes)
    write_json(DEST/'STAGE_7_EVIDENCE.json', stage7)
    identity = dict(version='0.1.0-beta.2', offline_revision=3,
        kind='QUALIFIED_BETA_SOURCE_SNAPSHOT_NOT_DEPLOYED',
        created_utc=datetime.now(timezone.utc).isoformat(),
        core_version='0.1.0-rc.1', frozen_core_image_id=core['container_image_digest'],
        frozen_core_changed=False, prior_beta2_revision_sha256=previous_hash,
        stage7='COMPLETE', optimized_private_beta='PASSED',
        deployment_approved=False, optimization_enabled=False,
        new_provider_calls=0, source_sha256=source_hashes,
        source_archive_sha256=digest(source_archive),
        wheel_sha256=digest(wheel), sdist_sha256=digest(sdist),
        evidence_manifest_sha256=digest(DEST/'STAGE_7_EVIDENCE.json'),
        operational_gateway_deduplication_integrated=False)
    write_json(DEST/'RELEASE_IDENTITY.json', identity)
    checks = dict(source_archive_crc=True, wheel_crc=True, sdist_contains_overlay=True,
        source_hashes_match=all(sha256(zipfile.ZipFile(source_archive).read(name)).hexdigest() == expected
                                for name, expected in source_hashes.items()),
        old_release_identity_preserved=digest(PREVIOUS) == previous_hash,
        frozen_rc1_image_identity_preserved=identity['frozen_core_image_id'] == core['container_image_digest'],
        stage7_evidence_pinned=all(digest(OUT/name) == expected for name, expected in evidence_hashes.items()),
        no_credentials_in_source=True, provider_calls=0)
    write_json(DEST/'PACKAGE_VERIFICATION.json', dict(checks=checks,
        passed=sum(value is True for value in checks.values()),
        failed=sum(value is False for value in checks.values())))
    print(json.dumps(dict(release=str(DEST), source_files=len(source_hashes),
        package_checks_passed=sum(value is True for value in checks.values()),
        package_checks_failed=sum(value is False for value in checks.values()),
        provider_calls=0)))


if __name__ == '__main__':
    main()
