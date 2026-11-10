"""Local-only candidate scanning, payload checks and regression orchestration."""
import json
from pathlib import Path
import shutil
import subprocess
import sys

ROOT=Path('/mnt/c/Users/Admin/Documents/Codex/2026-09-26/https-chatgpt-com-share-6ab730e7-0e6c')
OUT=ROOT/'work/security-closure'
SOURCE=ROOT/'outputs/siriusx'
STAGE=Path('/var/tmp/siriusx-security/source')
IMAGE='siriusx-optimizer:rc1-security-candidate'
TRIVY='/var/tmp/siriusx-rc1/trivy/trivy'

def run(args,name,timeout=180,input=None,cwd=None):
    p=subprocess.run(args,input=input,capture_output=True,text=True,timeout=timeout,cwd=cwd)
    (OUT/(name+'.json')).write_text(json.dumps({'command':args,'exit_code':p.returncode,'stdout':p.stdout,'stderr':p.stderr},indent=2))
    print(name,p.returncode,flush=True)
    return p

run(['docker','image','inspect',IMAGE],'candidate-image-inspect')
run([TRIVY,'image','--scanners','vuln','--format','json','--output',str(OUT/'candidate-scan.json'),IMAGE],'candidate-trivy',timeout=300)
run([TRIVY,'image','--format','cyclonedx','--output',str(OUT/'candidate-sbom.cdx.json'),IMAGE],'candidate-sbom',timeout=300)
run(['docker','run','--rm','--read-only','--entrypoint','python',IMAGE,'-c',"from pathlib import Path; print(Path('/opt/siriusx/runtime-package-changes.json').read_text())"],'candidate-package-changes')
check="""
import ctypes,hashlib,importlib,json,pathlib,sys
from importlib.metadata import distributions
root=pathlib.Path('/usr/local/lib/python3.12/lib-dynload')
results={}
for p in root.glob('*.so'):
 name=p.name.split('.')[0]
 try: importlib.import_module(name); results[name]='PASS'
 except Exception as exc: results[name]=type(exc).__name__
z=ctypes.CDLL('/lib/x86_64-linux-gnu/libz.so.1')
tools=['apt','apt-get','dpkg','perl','mount','nsenter','infocmp','gzip','tar','gcc','git','curl','wget','node','npm','bash','sh']
inventory={'native_extension_imports':results,'native_import_failures':[k for k,v in results.items() if v!='PASS'],
 'tools_present':{name:any((pathlib.Path(p)/name).exists() for p in ['/usr/bin','/usr/sbin','/bin','/sbin']) for name in tools},
 'zlib_minizip_symbol_present':hasattr(z,'zipOpenNewFileInZip4_64'),
 'distributions':sorted((d.metadata['Name'],d.version) for d in distributions()),
 'python_version':sys.version,'os_release':pathlib.Path('/etc/os-release').read_text(),
 'status':pathlib.Path('/var/lib/dpkg/status').read_text()}
print(json.dumps(inventory,indent=2))
"""
run(['docker','run','--rm','--read-only','--cap-drop=ALL','--security-opt=no-new-privileges','--entrypoint','python',IMAGE,'-c',check],'candidate-runtime')
shutil.copytree(SOURCE,STAGE,dirs_exist_ok=True,ignore=shutil.ignore_patterns('__pycache__','.pytest_cache','.ruff_cache','.mypy_cache','node_modules','dist','.git','*.egg-info'))
(STAGE/'dist').mkdir(exist_ok=True)
manifest=json.loads((SOURCE/'dist/RELEASE_MANIFEST.json').read_text()); manifest['image_tag']=IMAGE
(STAGE/'dist/RELEASE_MANIFEST.json').write_text(json.dumps(manifest))
verify=STAGE/'scripts/verification'
shutil.copyfile(OUT/'forensic_runner.py',verify/'forensic_runner.py')
run(['docker','run','--rm','--read-only','--cap-drop=ALL','--security-opt=no-new-privileges','--memory=512m','--cpus=1','--pids-limit=96','--tmpfs','/tmp:rw,nosuid,noexec,size=16777216,uid=10001,gid=10001','--mount',f'type=bind,src={verify},dst=/verification,readonly','-e','SIRIUSX_ARTIFACT_CONTAINER=true','--entrypoint','python',IMAGE,'/verification/forensic_runner.py'],'candidate-forensic-artifact',timeout=180)
run(['/var/tmp/siriusx-rc-tools/bin/python',str(verify/'container_probe.py')],'candidate-container-regression',timeout=900)
shutil.copyfile(STAGE/'dist/CONTAINER_VERIFICATION.json',OUT/'candidate-container-verification.json')
run(['/var/tmp/siriusx-rc-tools/bin/python','-m','pytest','tests'],'candidate-source-regression',timeout=900,cwd=STAGE)
