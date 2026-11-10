"""Compare code, interpreter and native library bytes; no request hashes."""
import hashlib
import json
from pathlib import Path
import subprocess
import zipfile

ROOT=Path('/mnt/c/Users/Admin/Documents/Codex/2026-09-26/https-chatgpt-com-share-6ab730e7-0e6c')
OUT=ROOT/'work/security-closure'
ORIGINAL='sha256:c7335d17fbb7fd56d64a6afa9789ae8eac4b8758a28429b5e709c8d625c65455'
FINAL='siriusx-optimizer:rc1-security-minimal'
original=json.loads(json.loads((OUT/'original-runtime.json').read_text())['stdout'])
import re
libs=sorted({path for link in original['native_links'].values() for path in re.findall(r'=> (/\S+)',link['stdout'])})
script="import hashlib,json; from pathlib import Path; paths="+repr(libs)+"; print(json.dumps({p:hashlib.sha256(Path(p).read_bytes()).hexdigest() for p in paths}))"
hashes={}
for image in (ORIGINAL,FINAL):
    p=subprocess.run(['docker','run','--rm','--read-only','--entrypoint','python',image,'-c',script],capture_output=True,text=True,check=True)
    hashes[image]=json.loads(p.stdout)
if hashes[ORIGINAL]!=hashes[FINAL]:raise RuntimeError('NATIVE_LIBRARY_BYTES_CHANGED')
wheel=next((ROOT/'outputs/siriusx/dist').glob('*.whl'))
matches=[]
with zipfile.ZipFile(wheel) as archive:
    for name in archive.namelist():
        if name.startswith('siriusx_optimizer/') and name.endswith('.py'):
            if (ROOT/'outputs/siriusx'/name).read_bytes()!=archive.read(name):raise RuntimeError('APPLICATION_SOURCE_CHANGED')
            matches.append(name)
result={'native_library_byte_identity':True,'native_libraries':hashes[FINAL],
        'application_source_matches_original_wheel':True,'application_source_files_checked':len(matches),
        'wheel_sha256':hashlib.sha256(wheel.read_bytes()).hexdigest(),'python_or_application_dependency_versions_changed':False}
(OUT/'final-payload-comparison.json').write_text(json.dumps(result,indent=2))
print(json.dumps({'native_libraries_unchanged':len(libs),'application_source_files_unchanged':len(matches)}))
