"""Run every collected case; a hung test is a failure, never a skip/xfail.

After a hard watchdog stop, restart only cases that have not been attempted.
Worker job handles close when the test process exits, killing owned workers.
"""
import json, os, subprocess, sys, threading, time
from pathlib import Path
BASE=Path(__file__).resolve().parent
REPO=BASE.parent/'outputs'/'siriusx'
sys.path[:0]=[str(REPO),str(REPO/'tests'),str(BASE/'test-deps'),str(BASE/'gateway-deps')]
_WRITE, _SEEK, _TRUNCATE = os.write, os.lseek, os.ftruncate


class Evidence:
    def __init__(self, target):
        self.target=target
        self.records={}
        self.current=None
        self.started=time.monotonic()
        self.done=False
        # Keep runner metadata I/O independent of application persistence traps.
        self.fd=os.open(target,os.O_CREAT|os.O_TRUNC|os.O_WRONLY,0o600)
        self.diagnostics=os.open(BASE/(target.stem+'-failures.log'),os.O_CREAT|os.O_TRUNC|os.O_WRONLY,0o600)
    def flush(self):
        data=json.dumps({'results':self.records,'active':self.current},ensure_ascii=True).encode('utf-8')
        _SEEK(self.fd,0,0); _TRUNCATE(self.fd,0); _WRITE(self.fd,data)
    def pytest_collection_finish(self, session):
        (BASE/'all-nodeids.json').write_text(json.dumps([item.nodeid for item in session.items]),encoding='utf-8')
    def pytest_runtest_logstart(self, nodeid, location):
        self.current=nodeid; self.started=time.monotonic(); self.flush()
    def pytest_runtest_logreport(self, report):
        if report.failed:
            self.records[report.nodeid]='failed'
            _WRITE(self.diagnostics,(report.nodeid+'\n'+str(report.longrepr)+'\n\n').encode('utf-8'))
        elif report.when=='call' and report.nodeid not in self.records: self.records[report.nodeid]=report.outcome
        self.flush()
    def pytest_runtest_logfinish(self,nodeid,location):
        self.current=None; self.flush()
    def watch(self):
        while not self.done:
            time.sleep(0.2)
            # Existing and new 105-cycle stress tests are intentionally longer.
            limit=150 if self.current and ('100_timeout' in self.current or '105_legacy' in self.current) else 25
            if self.current and time.monotonic()-self.started>limit:
                self.records[self.current]='failed_timeout'
                self.flush()
                os._exit(124)


def child():
    import pytest
    mode=sys.argv[2]
    target=BASE/('suite-'+mode+'.json')
    plugin=Evidence(target)
    if mode=='collect':
        result=pytest.main(['-p','no:cacheprovider','--collect-only','-q'],plugins=[plugin])
    else:
        thread=threading.Thread(target=plugin.watch,daemon=True,name='test-watchdog'); thread.start()
        selected=json.loads((BASE/'selected-nodeids.json').read_text(encoding='utf-8'))
        result=pytest.main(['-p','no:cacheprovider','--tb=short']+selected,plugins=[plugin])
        plugin.done=True; thread.join(1); plugin.flush()
    raise SystemExit(result)


def parent():
    with (BASE/'suite-collection.log').open('w',encoding='utf-8') as output:
        result=subprocess.run([sys.executable,'-B',str(Path(__file__).resolve()),'--child','collect'],cwd=REPO,stdout=output,stderr=subprocess.STDOUT)
    if result.returncode:
        raise SystemExit('Test collection failed; see work/suite-collection.log')
    all_cases=json.loads((BASE/'all-nodeids.json').read_text(encoding='utf-8'))
    attempted={}; iteration=0
    while len(attempted)<len(all_cases):
        iteration+=1
        remaining=[case for case in all_cases if case not in attempted]
        (BASE/'selected-nodeids.json').write_text(json.dumps(remaining),encoding='utf-8')
        mode=str(iteration)
        with (BASE/('suite-run-'+mode+'.log')).open('w',encoding='utf-8') as output:
            result=subprocess.run([sys.executable,'-B',str(Path(__file__).resolve()),'--child',mode],cwd=REPO,stdout=output,stderr=subprocess.STDOUT)
        evidence=BASE/('suite-'+mode+'.json')
        if not evidence.exists(): raise SystemExit('Test runner did not produce evidence')
        results=json.loads(evidence.read_text(encoding='utf-8'))['results']
        if not results: raise SystemExit('Test execution made no progress')
        attempted.update(results)
        print(json.dumps({'attempted':len(attempted),'total':len(all_cases),'batch_exit':result.returncode}),flush=True)
    report={'total':len(all_cases),'passed':sum(value=='passed' for value in attempted.values()),
        'failed':sum(value.startswith('failed') for value in attempted.values()),
        'other':{case:value for case,value in attempted.items() if value not in {'passed','failed','failed_timeout'}},
        'failures':{case:value for case,value in attempted.items() if value.startswith('failed')}}
    (BASE/'full-suite-result.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps(report),flush=True)


if __name__=='__main__':
    if '--child' in sys.argv: child()
    else: parent()
