"""Verify this provider configuration without reading bodies or credentials."""
from pathlib import Path
import subprocess
import json

root = Path('/mnt/c/Users/Admin/Documents/Codex/2026-09-26/https-chatgpt-com-share-6ab730e7-0e6c/outputs/staging-inception-rc1')
container = json.loads(subprocess.check_output(['docker', 'inspect', 'siriusx-inception-staging-rc1-gateway-1']))[0]
host = container['HostConfig']
config = container['Config']
assert container['Image'] == 'sha256:08ec96dae5e18e03722d23f4df570f79f4055f3d3f701bafb38802700fb2a0fe'
assert container['State']['Running']
assert config['User'] == '10001:10001' and host['ReadonlyRootfs']
assert host['LogConfig']['Type'] == 'none'
assert host['Memory'] == 536870912 and host['NanoCpus'] == 1_000_000_000 and host['PidsLimit'] == 64
assert host['CapDrop'] == ['ALL'] and 'no-new-privileges:true' in host['SecurityOpt']
assert host['PortBindings']['8080/tcp'] == [{'HostIp': '127.0.0.1', 'HostPort': '8183'}]
base = json.loads(subprocess.check_output(['docker', 'image', 'inspect', container['Image']]))[0]
base_environment = {v.partition('=')[0]: v for v in base['Config']['Env']}
for item in config['Env']:
    name = item.partition('=')[0].lower()
    if name == 'gpg_key':
        # Public Python signing-key fingerprint shipped in the frozen base.
        assert item == base_environment['GPG_KEY']
        continue
    assert not any(part in name for part in ('key', 'secret', 'token', 'authorization'))
result = {'image_digest_verified': True, 'running': True, 'user': config['User'],
          'read_only': True, 'loopback_port': 8183, 'docker_logs': 'none',
          'memory_bytes': host['Memory'], 'cpus': 1, 'pid_limit': 64,
          'cap_drop_all': True, 'no_new_privileges': True, 'credential_environment': False}
(root / 'DEPLOYMENT_VERIFICATION.json').write_text(json.dumps(result, indent=2) + '\n')
print(json.dumps(result))
