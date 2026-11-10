"""Importable TEST DATA callback references; never imported in the parent to execute."""
import os
import time
from threading import Event


def echo(value):
    return value


def sleep_forever(value):
    while True:
        time.sleep(60)


def cpu_forever(value):
    while True:
        pass


def crash(value):
    os._exit(73)


def malformed(value):
    return object()


def leak(value):
    import logging
    print(value)
    logging.critical('%s', value)
    raise RuntimeError(value)


class Stateful:
    def __init__(self):
        self.calls = 0

    def count(self, text):
        self.calls += 1
        return len(text)


class Unsupported:
    def __init__(self):
        self.event = Event()

    def count(self, text):
        raise AssertionError('Unsupported method executed')


class HostileDescriptor:
    @property
    def count(self):
        while True:
            pass


def process_identity(value):
    from multiprocessing import current_process
    return {'pid': os.getpid(), 'name': current_process().name}


def privacy_stop(value):
    from siriusx_optimizer.gateway.security import GatewayError, GatewayCode
    raise GatewayError(GatewayCode.PRIVACY_POLICY_BLOCKED, 403)


def route_stop(value):
    from siriusx_optimizer.gateway.security import GatewayError, GatewayCode
    raise GatewayError(GatewayCode.PROVIDER_ROUTE_FORBIDDEN, 403)
