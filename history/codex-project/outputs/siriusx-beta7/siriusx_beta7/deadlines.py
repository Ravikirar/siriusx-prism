"""Bounded, phase-specific owner upstream deadlines."""
import asyncio
import math
from dataclasses import dataclass

import httpx
from siriusx_beta2.errors import BetaError, Code


@dataclass(frozen=True)
class OwnerDeadlines:
    connect_seconds: float = 5
    write_seconds: float = 10
    response_header_seconds: float = 60
    body_seconds: float = 15
    total_seconds: float = 80

    def __post_init__(self):
        values = (self.connect_seconds, self.write_seconds,
                  self.response_header_seconds, self.body_seconds, self.total_seconds)
        if (any(type(value) not in (int, float) or not math.isfinite(value)
                or not 0 < value <= 90 for value in values)
                or self.connect_seconds > 10 or self.write_seconds > 15
                or self.response_header_seconds > 60 or self.body_seconds > 20
                or not self.response_header_seconds + self.body_seconds <= self.total_seconds <= 90):
            raise ValueError('BETA7_TIMEOUT_CONFIGURATION_INVALID')

    def httpx_timeout(self):
        return httpx.Timeout(connect=self.connect_seconds, write=self.write_seconds,
                             read=self.response_header_seconds, pool=self.connect_seconds)


DEFAULT_DEADLINES = OwnerDeadlines()


class UpstreamPhaseTimeout(BetaError):
    """Only a closed metadata stage; exception text cannot include payloads."""
    STAGES = frozenset({'CONNECT_TIMEOUT', 'WRITE_TIMEOUT',
        'UPSTREAM_RESPONSE_HEADER_TIMEOUT', 'READ_BODY_TIMEOUT',
        'TOTAL_REQUEST_TIMEOUT'})

    def __init__(self, stage):
        if stage not in self.STAGES:
            raise ValueError('BETA7_TIMEOUT_STAGE_INVALID')
        self.stage = stage
        super().__init__(Code.TIMEOUT, 504)


def classify_header_timeout(error):
    if isinstance(error, (httpx.ConnectTimeout, httpx.PoolTimeout)):
        return UpstreamPhaseTimeout('CONNECT_TIMEOUT')
    if isinstance(error, httpx.WriteTimeout):
        return UpstreamPhaseTimeout('WRITE_TIMEOUT')
    return UpstreamPhaseTimeout('UPSTREAM_RESPONSE_HEADER_TIMEOUT')


async def await_headers(client, request, deadlines=DEFAULT_DEADLINES):
    try:
        return await asyncio.wait_for(client.send(request, stream=True,
            follow_redirects=False), deadlines.response_header_seconds)
    except (httpx.TimeoutException, TimeoutError) as error:
        raise classify_header_timeout(error) from None


async def read_body(response, maximum_bytes, deadlines=DEFAULT_DEADLINES):
    data = bytearray()
    try:
        async with asyncio.timeout(deadlines.body_seconds):
            async for chunk in response.aiter_bytes():
                data.extend(chunk)
                if len(data) > maximum_bytes:
                    raise BetaError(Code.UPSTREAM, 502)
    except (httpx.TimeoutException, TimeoutError):
        raise UpstreamPhaseTimeout('READ_BODY_TIMEOUT') from None
    return bytes(data)
