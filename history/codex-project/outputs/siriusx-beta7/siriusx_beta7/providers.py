"""Phase-bounded owner adapters using the existing Gemini/Inception protocols."""
import asyncio
import json
from time import perf_counter

import httpx
from siriusx_beta2 import provider as gemini_v2
from siriusx_beta2.errors import BetaError, Code
from siriusx_beta6.provider import InceptionProvider
from siriusx_optimizer.gateway.security import disable_transport_logging

from .deadlines import (
    DEFAULT_DEADLINES,
    OwnerDeadlines,
    UpstreamPhaseTimeout,
    await_headers,
    read_body,
)
from .http import OwnerProviderHTTP


class GeminiOwnerProvider(gemini_v2.GeminiProvider):
    def __init__(self, config, *, transport=None, base=gemini_v2.BASE,
                 protocol=gemini_v2.p, deadlines: OwnerDeadlines = DEFAULT_DEADLINES):
        self.config, self.base, self.protocol, self.deadlines = config, base, protocol, deadlines
        disable_transport_logging()
        self.client = httpx.AsyncClient(transport=transport, timeout=deadlines.httpx_timeout(),
            trust_env=False, follow_redirects=False,
            limits=httpx.Limits(max_connections=2, max_keepalive_connections=1))

    async def _send(self, suffix, payload, key, streaming=False):
        request = self.client.build_request('POST', self.base + suffix,
            content=self.protocol.encode(payload), headers={
                'x-goog-api-key': key, 'content-type': 'application/json'})
        try:
            response = await await_headers(self.client, request, self.deadlines)
            if response.status_code != 200:
                await response.aclose()
                raise BetaError(Code.UPSTREAM, 502, provider_status=response.status_code)
            return response
        except httpx.HTTPError:
            raise BetaError(Code.UPSTREAM, 502) from None
        finally:
            request.headers.pop('x-goog-api-key', None)

    async def _json(self, response):
        try:
            data = await read_body(response, self.config.maximum_response_bytes, self.deadlines)
            return json.loads(data)
        except BetaError:
            raise
        except Exception:  # noqa: BLE001 - never reveal response content
            raise BetaError(Code.UPSTREAM, 502) from None
        finally:
            await response.aclose()

    async def generate(self, native, key, stream):
        if not stream:
            return await super().generate(native, key, False)
        started = perf_counter()
        response = await self._send(':streamGenerateContent?alt=sse', native, key, True)
        parser = self.protocol.SSE()
        size = 0
        ttft = None
        try:
            try:
                async with asyncio.timeout(self.deadlines.body_seconds):
                    async for chunk in response.aiter_bytes():
                        size += len(chunk)
                        if size > self.config.maximum_response_bytes:
                            raise BetaError(Code.UPSTREAM, 502)
                        parser.feed(chunk)
                        if ttft is None and parser.text:
                            ttft = (perf_counter() - started) * 1000
            except (httpx.TimeoutException, TimeoutError):
                raise UpstreamPhaseTimeout('READ_BODY_TIMEOUT') from None
            parser.finish()
            return parser.text, parser.counts, parser.model, ttft, (perf_counter()-started)*1000
        except BetaError:
            raise
        except Exception:  # noqa: BLE001 - never reveal streamed content
            raise BetaError(Code.UPSTREAM, 502) from None
        finally:
            await response.aclose()


class InceptionOwnerProvider(InceptionProvider):
    def __init__(self, *, transport=None, deadlines: OwnerDeadlines = DEFAULT_DEADLINES):
        super().__init__(transport=transport, timeout_seconds=deadlines.response_header_seconds)
        self.deadlines = deadlines
        self.http = OwnerProviderHTTP(deadlines=deadlines, transport=transport)

    async def generate(self, body, key):
        started = perf_counter()
        exchange = None
        try:
            wire = json.dumps(body, ensure_ascii=False, separators=(',', ':'),
                allow_nan=False).encode('utf-8')
            self.last_stage = 'CONNECTION_OR_RESPONSE_HEADERS'
            exchange = await self.http.open(self.route, wire, 'Bearer ' + key, stream=False)
            self.last_stage = 'RESPONSE_BODY'
            data = json.loads(await read_body(exchange.response, 65536, self.deadlines))
            self.last_stage = 'RESPONSE_VALIDATION'
            if (type(data) is not dict or data.get('model') != self.route.model or
                    type(data.get('choices')) is not list or len(data['choices']) != 1):
                raise ValueError
            choice = data['choices'][0]
            if (type(choice) is not dict or type(choice.get('message')) is not dict or
                    type(choice['message'].get('content')) is not str or
                    not choice['message']['content'] or choice.get('finish_reason') != 'stop'):
                raise ValueError
            usage = data.get('usage')
            if usage is not None and (type(usage) is not dict or any(
                    type(usage.get(name)) is not int or not 0 <= usage[name] <= 10000000
                    for name in ('prompt_tokens', 'completion_tokens', 'total_tokens')) or
                    usage['prompt_tokens'] + usage['completion_tokens'] != usage['total_tokens']):
                raise ValueError
            self.last_stage = 'COMPLETE'
            return choice['message']['content'], usage, self.route.model, (perf_counter()-started)*1000
        except BetaError:
            raise
        except Exception:  # noqa: BLE001 - never reveal provider content
            raise BetaError(Code.UPSTREAM, 502) from None
        finally:
            if exchange is not None:
                await exchange.aclose()
