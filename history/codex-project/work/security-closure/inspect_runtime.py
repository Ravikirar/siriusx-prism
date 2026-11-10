import ctypes
import ctypes.util
import importlib.util
import json
from pathlib import Path
import subprocess
import sys

def command(args):
    p=subprocess.run(args, text=True, capture_output=True)
    return {'exit_code':p.returncode,'stdout':p.stdout,'stderr':p.stderr}

packages=command(['dpkg-query','-W','-f=${binary:Package}\t${Version}\t${Essential}\t${Depends}\n'])
files={name: command(['dpkg-query','-L',name]) for name in ('perl-base','libsqlite3-0','libacl1','mount','util-linux','util-linux-extra','ncurses-bin','libsystemd0','libudev1','zlib1g')}
modules={name:command(['perl','-M'+name,'-e','print "LOADED"']) for name in ('Archive::Tar','IO::Compress','File::GlobMapper','Storable')}
stdlib=Path('/usr/local/lib/python3.12')
elf=[Path('/usr/local/bin/python3.12'),Path('/usr/local/lib/libpython3.12.so.1.0'),*stdlib.glob('lib-dynload/*.so'),*Path('/opt/runtime').rglob('*.so')]
links={str(path):command(['ldd',str(path)]) for path in elf}
library=ctypes.CDLL(ctypes.util.find_library('z'))
symbols={name:hasattr(library,name) for name in ('zipOpenNewFileInZip4_64','inflate','deflate')}
import sqlite3
sqlite={'version':sqlite3.sqlite_version,'compile_options':[row[0] for row in sqlite3.connect(':memory:').execute('pragma compile_options')]}
result={'packages':packages,'package_files':files,'perl_modules':modules,'perl_build':command(['perl','-V:ptrsize','-V:archname']),
        'native_links':links,'zlib_symbols':symbols,'pyminizip_present':importlib.util.find_spec('pyminizip') is not None,'sqlite':sqlite,
        'fstab':Path('/etc/fstab').read_text(),'homed_present':Path('/usr/lib/systemd/systemd-homed').exists(),
        'tools':{name:command(['which',name]) for name in ('apt','dpkg','gcc','cc','git','curl','wget','node','npm','tar','gzip','sh','bash','infocmp','mount','nsenter')},
        'setuid_files':[str(p) for directory in ('/usr/bin','/usr/sbin') for p in Path(directory).iterdir() if p.is_file() and p.stat().st_mode & 0o6000]}
print(json.dumps(result,indent=2))
