"""Test-side policy updates; this object is never registered as an app callback."""
from dataclasses import replace
from siriusx_optimizer.gateway.security import SecurityPolicy
from siriusx_optimizer import PrivacyStatus


class RevocablePolicy:
    def __init__(self, provider='AUDIT', model='MODEL'):
        self.provider, self.model = provider, model
        self.policy = SecurityPolicy(privacy_status=PrivacyStatus.ALLOWED,
            allowed_routes=frozenset({(provider, model)}))
        self.pipeline = None

    @property
    def allowed(self):
        return bool(self.policy.allowed_routes)

    @allowed.setter
    def allowed(self, value):
        self.policy = replace(self.policy, allowed_routes=frozenset({(self.provider, self.model)}) if value else frozenset())
        if self.pipeline is not None:
            self.pipeline.security = self.policy

    def bind(self, pipeline):
        self.pipeline = pipeline
        pipeline.security = self.policy


class FaultPolicy(RevocablePolicy):
    def __init__(self, mode='route', provider='AUDIT', model='MODEL'):
        super().__init__(provider, model)
        self.mode=mode

    @property
    def revoked(self):
        return self.policy.privacy_status is PrivacyStatus.BLOCKED or not self.allowed

    @revoked.setter
    def revoked(self, value):
        if value and self.mode == 'privacy':
            self.policy=replace(self.policy,privacy_status=PrivacyStatus.BLOCKED)
            if self.pipeline is not None: self.pipeline.security=self.policy
        elif value and self.mode == 'route':
            self.allowed=False


class WorkerObservation:
    """Test-only metadata observation of real supervisor admission/reaping."""
    def __init__(self, service, *, target=1, entered=None, exited=None, action=None, started=False, release=None):
        from threading import Thread, Event
        from time import monotonic, sleep
        self.peak=0; self.done=Event()
        def observe():
            deadline=monotonic()+20
            seen=False
            while not self.done.is_set() and monotonic()<deadline:
                stats=service.stats(); self.peak=max(self.peak,stats['inflight'])
                ready=stats['callbacks_started']>=target if started else stats['inflight']>0 and stats['spawned']>=target-1
                if ready and not seen:
                    seen=True
                    if action is not None: action()
                    if entered is not None: entered.set()
                    if release is not None:
                        release.wait(3); service.close()
                if seen and stats['inflight']==0 and stats['spawned']==stats['reaped']:
                    if exited is not None: exited.set()
                    if exited is not None or release is not None: return
                sleep(0.001)
        self.thread=Thread(target=observe,name='test-worker-metadata',daemon=True)
        self.thread.start()

    def close(self):
        self.done.set(); self.thread.join(1)
