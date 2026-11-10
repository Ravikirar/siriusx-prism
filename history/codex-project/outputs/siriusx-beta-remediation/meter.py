"""Offline-only monotonic spans. Never captures arguments, text or results."""
from collections import defaultdict
from contextlib import contextmanager
from contextvars import ContextVar
from functools import wraps
from time import perf_counter_ns


class Meter:
    def __init__(self):
        self.stack=ContextVar('span_stack',default=())
        self.exclusive=defaultdict(float)
        self.inclusive=defaultdict(float)
        self.calls=defaultdict(int)

    @contextmanager
    def span(self,name):
        start=perf_counter_ns();frame=[0]
        previous=self.stack.get();token=self.stack.set(previous+(frame,))
        try:yield
        finally:
            elapsed=perf_counter_ns()-start
            self.stack.reset(token)
            if previous:previous[-1][0]+=elapsed
            self.exclusive[name]+=(elapsed-frame[0])/1000000
            self.inclusive[name]+=elapsed/1000000
            self.calls[name]+=1

    def wrap(self,name,operation):
        @wraps(operation)
        def call(*args,**kwargs):
            with self.span(name):return operation(*args,**kwargs)
        return call

    def metadata(self):
        return {'exclusive_ms':dict(self.exclusive),'inclusive_ms':dict(self.inclusive),'calls':dict(self.calls)}


@contextmanager
def patched(meter,items):
    originals=[]
    try:
        for obj,name,tag in items:
            old=getattr(obj,name);originals.append((obj,name,old))
            setattr(obj,name,meter.wrap(tag,old))
        yield
    finally:
        for obj,name,old in reversed(originals):setattr(obj,name,old)
