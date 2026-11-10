"""Separate memory/layout diagnostics, never release-gate timing."""
from dataclasses import asdict
import json
from pathlib import Path
import socket
import tracemalloc

from probe_common import Job,fixture,LAYOUTS,contract,linear_context,MAX_NATIVE_BYTES
from siriusx_beta2 import fixtures as f
from integrity_snapshot import prepare_integrity_snapshot,checked_integrity

HERE=Path(__file__).resolve().parent


def no_network(*args,**kwargs):raise AssertionError('OFFLINE_NETWORK_FORBIDDEN')


def main():
    rows=[]
    connect,create=socket.socket.connect,socket.create_connection
    socket.socket.connect,socket.create_connection=no_network,no_network
    try:
        for layout in LAYOUTS:
            request,removed=fixture(Job('MAXIMUM',layout))
            config,pricing,caps=contract()
            ctx=linear_context(request,removed,pricing,caps,config.execution_usd_per_second)
            candidate=f.distinct(request)
            size=len(f.p.encode(f.native(f.render(request))))
            assert size==MAX_NATIVE_BYTES
            tracemalloc.start()
            snapshot=prepare_integrity_snapshot(request,ctx)
            result,delta=checked_integrity(request,candidate,ctx,snapshot=snapshot)
            current,peak=tracemalloc.get_traced_memory()
            tracemalloc.stop()
            assert result.status.value=='PASS' and len(delta.removed_unit_ids)==len(removed)
            assert peak<32*1024*1024
            rows.append({'job':asdict(Job('MAXIMUM',layout)),'quality':'PASS','bytes':size,
                'python_peak_bytes':peak,'python_remaining_bytes':current,'network_calls':0,
                'timing_is_qualification':False,'diagnostic_memory_limit_bytes':32*1024*1024})
        malformed=0
        for i in range(500):
            try:Job('INVALID_'+str(i))
            except ValueError:malformed+=1
        assert malformed==500
    finally:
        socket.socket.connect,socket.create_connection=connect,create
    value={'memory':rows,'malformed_refused':malformed,'network_calls':0,'live_calls':0,
        'process_isolation_unchanged':True,'rss_limit_not_inferred_from_tracemalloc':True}
    (HERE/'stress-results.json').write_text(json.dumps(value,indent=2),encoding='utf-8')
    print(json.dumps({'layouts_passed':len(rows),'malformed_refused':malformed,
                      'python_peak_bytes':max(row['python_peak_bytes'] for row in rows)}))


if __name__=='__main__':main()
