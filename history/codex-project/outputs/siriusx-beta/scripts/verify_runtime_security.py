"""Fail-closed verification of RC1's reviewed, exact runtime applicability facts.

No CVE/severity ignore file: raw scan rows remain in the output. Changed code,
native libraries, inventory, entrypoint or new findings require another review.
Run outside the image after its artifact/lifecycle tests, never as a request hook.
"""
import argparse
from collections import Counter
import json
from pathlib import Path
import subprocess


def inspect_runtime(image, policy):
    script = """
import ctypes,hashlib,importlib.metadata,importlib.util,json
from pathlib import Path
paths=POLICY_PATHS
hashes={p:hashlib.sha256(Path(p).read_bytes()).hexdigest() for p in paths}
packages=json.loads(Path('/opt/siriusx/runtime-package-changes.json').read_text())
z=ctypes.CDLL('/lib/x86_64-linux-gnu/libz.so.1')
targets=['/usr/bin/infocmp','/usr/bin/mount','/usr/bin/nsenter','/usr/bin/perl',
         '/usr/lib/systemd/systemd-homed','/usr/lib/x86_64-linux-gnu/libmount.so.1']
print(json.dumps({'hashes':hashes,'retained_packages':packages['retained_packages'],
 'removed_payloads_absent':all(not Path(p).exists() and not Path(p).is_symlink() for r in packages['removed_packages'] for p in r['removed_payload_paths']),
 'targets_absent':all(not Path(p).exists() for p in targets),
 'minizip_symbol_absent':not hasattr(z,'zipOpenNewFileInZip4_64'),
 'pyminizip_absent':importlib.util.find_spec('pyminizip') is None,
 'distributions':sorted((d.metadata['Name'],d.version) for d in importlib.metadata.distributions())}))
""".replace('POLICY_PATHS', repr(sorted(policy['payload_sha256'])))
    result = subprocess.run(['docker', 'run', '--rm', '--read-only', '--cap-drop=ALL',
        '--security-opt=no-new-privileges', '--network=none', '--entrypoint', 'python', image, '-c', script],
        capture_output=True, text=True, timeout=90, check=True)
    return json.loads(result.stdout)


def assess(scan, policy, runtime, image):
    failures = []
    if runtime['hashes'] != policy['payload_sha256']:
        failures.append('REVIEWED_CODE_OR_NATIVE_PAYLOAD_CHANGED')
    if runtime['retained_packages'] != policy['retained_packages']:
        failures.append('REVIEWED_PACKAGE_INVENTORY_CHANGED')
    if runtime['distributions'] != policy['distributions']:
        failures.append('REVIEWED_APPLICATION_DEPENDENCIES_CHANGED')
    if not all(runtime.get(key) is True for key in ('removed_payloads_absent', 'targets_absent',
                                                   'minizip_symbol_absent', 'pyminizip_absent')):
        failures.append('REVIEWED_COMPONENT_ABSENCE_CHANGED')
    config = image['Config']
    if (image['Architecture'] != 'amd64' or config['User'] != '10001:10001'
            or config['Cmd'] != ['siriusx-serve'] or config.get('Entrypoint')
            or config['Labels'].get('org.opencontainers.image.base.digest') != policy['base_digest']):
        failures.append('REVIEWED_LAUNCHER_OR_BASE_CHANGED')
    scan_ids = {scan.get('Metadata', {}).get('ImageID'), scan.get('ArtifactName')}
    if image['Id'] not in scan_ids:
        failures.append('SCAN_IMAGE_ID_MISMATCH')
    findings = []
    allowed = {(row['cve'], row['package']): row for row in policy['remaining_findings']}
    if (len(allowed) != len(policy['remaining_findings']) or any(row['disposition'] not in
            {'FALSE_POSITIVE', 'NOT_RUNTIME_REACHABLE'} for row in allowed.values())):
        failures.append('REVIEWED_DISPOSITIONS_INVALID')
    if not scan.get('Results'):
        failures.append('SCAN_RESULTS_MISSING')
    for target in scan.get('Results', []):
        for raw in target.get('Vulnerabilities', []):
            if raw['Severity'] not in ('HIGH', 'CRITICAL'):
                continue
            key = (raw['VulnerabilityID'], raw['PkgName'])
            reviewed = allowed.get(key)
            disposition = 'FIX_REQUIRED'
            if (reviewed is None or raw['InstalledVersion'] != reviewed['installed_version']
                    or raw['Severity'] != reviewed['severity']):
                failures.append('NEW_OR_CHANGED_HIGH_CRITICAL_FINDING')
            else:
                disposition = reviewed['disposition']
            findings.append({'cve': raw['VulnerabilityID'], 'package': raw['PkgName'],
                             'severity': raw['Severity'], 'disposition': disposition})
    return {'gate': 'BLOCKED' if failures else 'PASSED', 'image_digest': image['Id'],
            'raw_high_critical_findings': len(findings), 'findings_suppressed': False,
            'raw_severity_totals': dict(Counter(row['severity'] for row in findings)),
            'failure_codes': sorted(set(failures)), 'findings': findings,
            'scope': policy['scope'], 'residual_risk_acceptances': []}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--image', required=True)
    parser.add_argument('--scan', type=Path, required=True)
    parser.add_argument('--policy', type=Path, default=Path(__file__).resolve().parents[1] / 'config/rc1-runtime-security-policy.json')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    try:
        scan = json.loads(args.scan.read_text())
        policy = json.loads(args.policy.read_text())
        image = json.loads(subprocess.check_output(['docker', 'image', 'inspect', args.image], timeout=30))[0]
        result = assess(scan, policy, inspect_runtime(args.image, policy), image)
    except Exception:
        result = {'gate': 'BLOCKED', 'failure_codes': ['SECURITY_EVIDENCE_INVALID'], 'findings_suppressed': False}
    args.output.write_text(json.dumps(result, sort_keys=True, indent=2) + '\n')
    print(json.dumps({'gate': result['gate'], 'failure_codes': result['failure_codes']}))
    raise SystemExit(0 if result['gate'] == 'PASSED' else 1)


if __name__ == '__main__':
    main()
