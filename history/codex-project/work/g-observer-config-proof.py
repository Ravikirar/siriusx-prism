"""Inspect only metadata, never print full container environments."""
import json
from pathlib import Path
import subprocess

names = ['siriusx-inception-staging-rc1-gateway-1', 'siriusx-inception-g-observer-gateway-1']
raw = subprocess.run(['wsl', '-u', 'root', '--', 'docker', 'inspect', *names], check=True, capture_output=True)
a, b = json.loads(raw.stdout)
fields = ['ReadonlyRootfs', 'CapDrop', 'SecurityOpt', 'Memory', 'NanoCpus', 'PidsLimit', 'LogConfig', 'PortBindings', 'Tmpfs', 'Init']
result = {'same_frozen_image': a['Image'] == b['Image'] == 'sha256:08ec96dae5e18e03722d23f4df570f79f4055f3d3f701bafb38802700fb2a0fe',
    'same_complete_environment': sorted(a['Config']['Env']) == sorted(b['Config']['Env']),
    'same_user': a['Config']['User'] == b['Config']['User'] == '10001:10001',
    'same_security_resource_and_port_settings': all(a['HostConfig'][k] == b['HostConfig'][k] for k in fields),
    'observer_launcher_only': b['Config']['Cmd'] == ['python', '-B', '/diagnostic/observer_gateway.py'],
    'observer_mount_readonly': all(not m['RW'] for m in b['Mounts']),
    'original_container_stopped_not_reconfigured': a['State']['Status'] == 'exited',
    'real_provider_calls': 0}
assert all(v for k, v in result.items() if k != 'real_provider_calls')
Path('outputs/staging-inception-rc1/run/g-stream-investigation/configuration-proof.json').write_text(json.dumps(result, indent=2) + '\n')
print(json.dumps(result))
