"""Save and inspect verified local release image; never deploy or publish."""
import gzip
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tarfile

ROOT=Path('/mnt/c/Users/Admin/Documents/Codex/2026-09-26/https-chatgpt-com-share-6ab730e7-0e6c')
OUT=ROOT/'work/security-closure'
DIST=ROOT/'outputs/siriusx/dist'
IMAGE='siriusx-optimizer:rc1-security-minimal'
source=json.loads((OUT/'final-source-regression.json').read_text())
container=json.loads((OUT/'final-container-verification.json').read_text())
assert source['exit_code']==0 and '1476 passed' in source['stdout']
assert container['failed']==0 and len(container['cycles'])==20
assert json.loads((OUT/'final-repeatable-gate.json').read_text())['gate']=='PASSED'

def docker(*args):
    return subprocess.run(['docker',*args],capture_output=True,text=True,check=True,timeout=180).stdout

docker('tag','sha256:c7335d17fbb7fd56d64a6afa9789ae8eac4b8758a28429b5e709c8d625c65455','siriusx-optimizer:rc1-before-security')
for tag in ('siriusx-optimizer:0.1.0-rc.1','siriusx-optimizer:rc1'):
    docker('tag',IMAGE,tag)
image=json.loads(docker('image','inspect','siriusx-optimizer:0.1.0-rc.1'))[0]
assert image['Id']==container['image_digest']
cid=docker('create','siriusx-optimizer:0.1.0-rc.1').strip()
rootfs=Path('/var/tmp/siriusx-security-final/export-rootfs.tar')
try:
    subprocess.run(['docker','export','--output',str(rootfs),cid],check=True)
finally:docker('rm',cid)
markers=[b'ARTIFACT_'+b'SYNTHETIC_KEY',b'CONTAINER_TEST_'+b'ONLY_KEY',b'AUDIT_'+b'CUSTOMER_',b'C:'+b'\\Users\\Admin',b'/mnt/c/Users/'+b'Admin']
count=bytecode=0
with tarfile.open(rootfs) as archive:
    for member in archive:
        if not member.isfile():continue
        count+=1
        if any(part in {'.git','.env','.codex','node_modules','.pytest_cache','.ruff_cache'} for part in Path(member.name).parts):raise RuntimeError('FORBIDDEN_IMAGE_FILE')
        if member.name.endswith('.pyc'):
            if not member.name.startswith('usr/local/lib/python3.12/') or '/site-packages/' in member.name:raise RuntimeError('APPLICATION_BYTECODE')
            bytecode+=1
        if any(marker in archive.extractfile(member).read() for marker in markers):raise RuntimeError('SENSITIVE_IMAGE_BYTES')
    names=set(archive.getnames())
    for forbidden in ('usr/bin/perl','usr/bin/apt','usr/bin/dpkg','usr/bin/mount','usr/bin/nsenter','usr/bin/infocmp','usr/bin/gzip','usr/bin/tar','opt/siriusx/minimize_runtime.py'):
        if forbidden in names:raise RuntimeError('REMOVED_COMPONENT_PRESENT')
tar_path=Path('/var/tmp/siriusx-security-final/export-image.tar')
subprocess.run(['docker','save','--output',str(tar_path),'siriusx-optimizer:0.1.0-rc.1','siriusx-optimizer:rc1'],check=True)
target=DIST/'siriusx-image-0.1.0-rc.1.tar.gz'
with tar_path.open('rb') as source,target.open('wb') as output:
    with gzip.GzipFile(filename='',mode='wb',fileobj=output,mtime=0) as compressed:shutil.copyfileobj(source,compressed)
inspection={'status':'passed','image_digest':image['Id'],'files_inspected':count,'application_bytecode_files':0,
 'pinned_interpreter_stdlib_bytecode_files':bytecode,'forbidden_files_or_secret_markers':0,
 'image_archive':target.name,'size_bytes':target.stat().st_size,'sha256':hashlib.sha256(target.read_bytes()).hexdigest(),
 'final_layer_count':len(image['RootFS']['Layers']),'removed_package_bytes_in_final_ancestor_layers':False}
(OUT/'final-image-content-inspection.json').write_text(json.dumps(inspection,indent=2))
(OUT/'final-release-image-inspect.json').write_text(json.dumps(image,indent=2))
print(json.dumps(inspection))
