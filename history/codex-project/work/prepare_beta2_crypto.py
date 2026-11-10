"""Copy already installed bundled dependencies to an isolated test directory."""
import hashlib,json,shutil
from pathlib import Path
ROOT=Path(__file__).resolve().parent.parent
SOURCE=Path('C:/Users/Admin/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/Lib/site-packages')
TARGET=ROOT/'work/beta2-crypto-deps'
TARGET.mkdir(exist_ok=True)
names=['cryptography','cryptography-50.0.1.dist-info','cffi','cffi-2.1.1.dist-info',
       'pycparser','pycparser-3.0.dist-info','_cffi_backend.cp312-win_amd64.pyd']
for name in names:
    source=SOURCE/name;target=TARGET/name
    assert source.exists()
    if source.is_dir():shutil.copytree(source,target,dirs_exist_ok=True,ignore=shutil.ignore_patterns('__pycache__'))
    else:shutil.copy2(source,target)
files={p.relative_to(TARGET).as_posix():hashlib.sha256(p.read_bytes()).hexdigest()
       for p in TARGET.rglob('*') if p.is_file() and '__pycache__' not in p.parts}
evidence={'source':'ALREADY_INSTALLED_CODEX_BUNDLED_RUNTIME','downloaded':False,'installed_in_frozen_runtime':False,
          'cryptography':'50.0.1','cffi':'2.1.1','pycparser':'3.0','files_sha256':files}
(ROOT/'outputs/siriusx-beta2-remediation/dependency-copy.json').write_text(json.dumps(evidence,indent=2))
print(json.dumps({'copied_files':len(files),'downloaded':False,'frozen_runtime_changed':False}))
