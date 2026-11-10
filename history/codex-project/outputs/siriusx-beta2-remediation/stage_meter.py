"""Offline numeric timings only; never stores callback arguments or values."""
from collections import defaultdict
from contextlib import contextmanager
from contextvars import ContextVar
from time import perf_counter_ns, process_time_ns


class StageMeter:
    def __init__(self):
        self.stack=ContextVar('stage_stack',default=())
        self.wall=defaultdict(float);self.cpu=defaultdict(float)
        self.inclusive_wall=defaultdict(float);self.calls=defaultdict(int)

    @contextmanager
    def span(self,name):
        w,c=perf_counter_ns(),process_time_ns();frame=[0,0]
        previous=self.stack.get();token=self.stack.set(previous+(frame,))
        try:
            yield
        finally:
            elapsed,compute=perf_counter_ns()-w,process_time_ns()-c
            self.stack.reset(token)
            if previous:
                previous[-1][0]+=elapsed;previous[-1][1]+=compute
            self.wall[name]+=(elapsed-frame[0])/1000000
            self.cpu[name]+=max(0,compute-frame[1])/1000000
            self.inclusive_wall[name]+=elapsed/1000000
            self.calls[name]+=1

    def metadata(self):
        return {'wall_ms':dict(self.wall),'cpu_ms':dict(self.cpu),
                'inclusive_wall_ms':dict(self.inclusive_wall),'calls':dict(self.calls)}

