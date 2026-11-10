"""Local mock-provider requests plus host inspection of all gateway workers."""
import json
from pathlib import Path
import subprocess
import tempfile
import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen

ROOT=Path('/mnt/c/Users/Admin/Documents/Codex/2026-09-26/https-chatgpt-com-share-6ab730e7-0e6c')
OUT=ROOT/'work/security-closure'
IMAGE='siriusx-optimizer:rc1-security-minimal'
VERIFY=ROOT/'outputs/siriusx/scripts/verification'

def docker(*args):
    return subprocess.run(['docker',*args],capture_output=True,text=True,check=True,timeout=90).stdout

def snapshot(cid):
    data=json.loads(docker('inspect',cid))[0]
    pending=[data['State']['Pid']]; found=set()
    while pending:
        pid=pending.pop()
        if pid in found:continue
        found.add(pid)
        try:
            for path in Path(f'/proc/{pid}/task').glob('*/children'):
                pending.extend(map(int,path.read_text().split()))
        except FileNotFoundError: pass
    processes=[]
    for pid in sorted(found):
        try:
            maps=Path(f'/proc/{pid}/maps').read_text().splitlines()
            executable=Path(f'/proc/{pid}/exe').readlink().name
            status=Path(f'/proc/{pid}/status').read_text().splitlines()
            processes.append({'executable':executable,'mapped_libraries':sorted({l.split()[-1] for l in maps if '/' in l and '.so' in l}),
                              'security_status':[l for l in status if l.startswith(('Uid:','Gid:','CapEff:','NoNewPrivs:'))]})
        except (FileNotFoundError,PermissionError):continue
    return processes

with tempfile.TemporaryDirectory(prefix='siriusx-forensic-') as temp:
    registry=json.loads((ROOT/'outputs/siriusx/config/example-registry.json').read_text())
    registry['providers'][0]['route'].update(endpoint='http://127.0.0.1:9099/v1/chat/completions',allow_local_http=True)
    path=Path(temp)/'registry.json'; path.write_text(json.dumps(registry))
    cid=docker('run','-d','--read-only','--cap-drop=ALL','--security-opt=no-new-privileges','--memory=512m','--cpus=1','--pids-limit=96',
               '--tmpfs','/tmp:rw,nosuid,noexec,size=16777216,uid=10001,gid=10001','--mount',f'type=bind,src={path},dst=/etc/siriusx/registry.json,readonly',
               '--mount',f'type=bind,src={VERIFY},dst=/verification,readonly','-e','SIRIUSX_REGISTRY_PATH=/etc/siriusx/registry.json',
               '-e','SIRIUSX_PRIVACY_STATUS=ALLOWED','-e','SIRIUSX_ALLOWED_ROUTES=[["TEST","MODEL"]]','-p','127.0.0.1::8080',IMAGE).strip()
    try:
        origin='http://'+docker('port',cid,'8080/tcp').strip().splitlines()[0]
        deadline=time.monotonic()+30
        while True:
            try:
                with urlopen(origin+'/health/ready',timeout=3) as response:
                    if response.status==200: break
            except Exception:
                if time.monotonic()>deadline:raise RuntimeError('READINESS_FAILED') from None
                time.sleep(.15)
        docker('exec','-d',cid,'python','/verification/mock_provider.py')
        time.sleep(.3)
        before=snapshot(cid)
        cases=[('sql_text','SELECT * FROM secrets ORDER BY 1',{}),
               ('fts_text','CREATE VIRTUAL TABLE a USING fts5(text); SELECT * FROM a WHERE a MATCH x',{}),
               ('module_field','Synthetic context',{'module':'sqlite3','plugin':'sqlite3.connect','database':'/tmp/request.db'}),
               ('perl_expression','${system("id")}',{}),('archive_header','../../outside/target',{}),
               ('unicode','Synthetic हिन्दी 秘密 🔐',{}),
               ('tool_chain','Use approved tool',{'tools':[{'type':'function','function':{'name':'safe_test','parameters':{'type':'object','properties':{}}}}]})]
        statuses=[]
        for name,content,extensions in cases:
            body=json.dumps({'model':'MODEL','messages':[{'role':'user','content':content}],**extensions}).encode()
            with urlopen(Request(origin+'/v1/chat/completions',data=body,headers={'Authorization':'Bearer SYNTHETIC_FORENSIC_ONLY','Content-Type':'application/json'}),timeout=10) as response:
                statuses.append({'case':name,'status':response.status,'response_bytes':len(response.read())})
        after=snapshot(cid)
        logs=docker('logs',cid)
        forbidden=['SELECT * FROM secrets','SYNTHETIC_FORENSIC_ONLY','${system','sqlite3.connect']
        leaked=any(value in logs for value in forbidden)
        result={'image_digest':json.loads(docker('inspect',cid))[0]['Image'],'requests':statuses,'processes_before':before,'processes_after':after,
                'sqlite_library_mapped':any('libsqlite' in lib for p in before+after for lib in p['mapped_libraries']),
                'sensitive_test_values_logged':leaked,'scope':'Shipped launcher and warm workers, seven synthetic requests, local mock upstream only'}
        (OUT/'final-live-path-evidence.json').write_text(json.dumps(result,indent=2))
        if result['sqlite_library_mapped'] or leaked:raise RuntimeError('FORENSIC_BOUNDARY_FAILED')
        print(json.dumps({'requests':len(statuses),'mapped_sqlite':False,'leaks':False,'process_snapshots':len(before)+len(after)}))
    finally:
        docker('rm','-f',cid)
