"""The release applicability gate cannot accept changed facts or new findings."""
from copy import deepcopy
import importlib.util
from pathlib import Path
import pytest

SPEC = importlib.util.spec_from_file_location('rc_security_gate', Path(__file__).resolve().parents[2] / 'scripts/verify_runtime_security.py')
GATE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(GATE)


def evidence():
    policy = {'payload_sha256': {'/reviewed/code.py': 'reviewed'}, 'retained_packages': ['zlib1g'],
        'distributions': [['siriusx-optimizer', '0.1.0rc1']], 'base_digest': 'pinned-base', 'scope': 'reviewed-runtime',
        'remaining_findings': [{'cve': 'CVE-2023-45853', 'package': 'zlib1g', 'installed_version': 'reviewed-version',
                               'severity': 'CRITICAL', 'disposition': 'FALSE_POSITIVE'}]}
    runtime = {'hashes': dict(policy['payload_sha256']), 'retained_packages': ['zlib1g'],
        'distributions': deepcopy(policy['distributions']), 'removed_payloads_absent': True,
        'targets_absent': True, 'minizip_symbol_absent': True, 'pyminizip_absent': True}
    image = {'Id': 'sha256:reviewed', 'Architecture': 'amd64', 'Config': {'User': '10001:10001',
             'Cmd': ['siriusx-serve'], 'Labels': {'org.opencontainers.image.base.digest': 'pinned-base'}}}
    scan = {'Metadata': {'ImageID': image['Id']}, 'Results': [{'Vulnerabilities': [
        {'VulnerabilityID': 'CVE-2023-45853', 'PkgName': 'zlib1g', 'InstalledVersion': 'reviewed-version', 'Severity': 'CRITICAL'}]}]}
    return scan, policy, runtime, image


def test_exact_reviewed_evidence_retains_raw_finding():
    result = GATE.assess(*evidence())
    assert result['gate'] == 'PASSED'
    assert result['raw_high_critical_findings'] == 1
    assert result['findings_suppressed'] is False
    assert result['findings'][0]['disposition'] == 'FALSE_POSITIVE'


@pytest.mark.parametrize('mutation', ['new_cve', 'severity', 'version', 'code', 'inventory', 'dependency',
                                     'present_component', 'removed_payload', 'minizip', 'launcher', 'scan_identity', 'disposition', 'empty_scan'])
def test_changed_evidence_blocks_release(mutation):
    scan, policy, runtime, image = evidence()
    raw = scan['Results'][0]['Vulnerabilities'][0]
    if mutation == 'new_cve':
        raw['VulnerabilityID'] = 'CVE-2099-999999'
    elif mutation == 'severity':
        raw['Severity'] = 'HIGH'
    elif mutation == 'version':
        raw['InstalledVersion'] = 'unreviewed-version'
    elif mutation == 'code':
        runtime['hashes']['/reviewed/code.py'] = 'changed'
    elif mutation == 'inventory':
        runtime['retained_packages'].append('perl-base')
    elif mutation == 'dependency':
        runtime['distributions'].append(['unreviewed-plugin', '1'])
    elif mutation == 'present_component':
        runtime['targets_absent'] = False
    elif mutation == 'removed_payload':
        runtime['removed_payloads_absent'] = False
    elif mutation == 'minizip':
        runtime['minizip_symbol_absent'] = False
    elif mutation == 'launcher':
        image['Config']['Cmd'] = ['custom-plugin-server']
    elif mutation == 'scan_identity':
        scan['Metadata']['ImageID'] = 'sha256:other-image'
    elif mutation == 'disposition':
        policy['remaining_findings'][0]['disposition'] = 'UNCLASSIFIED'
    elif mutation == 'empty_scan':
        scan['Results'] = []
    result = GATE.assess(scan, policy, runtime, image)
    assert result['gate'] == 'BLOCKED'
    assert result['failure_codes']
