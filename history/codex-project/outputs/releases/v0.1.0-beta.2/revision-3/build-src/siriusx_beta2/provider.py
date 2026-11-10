"""Native accounting adapter; fixed route, timeout, no redirects or retries."""
import time
import httpx

from siriusx_optimizer.gateway.security import disable_transport_logging
from . import protocol as p
from .errors import BetaError, Code

BASE = 'https://generativelanguage.googleapis.com/v1beta/models/' + p.MODEL


class GeminiProvider:
    def __init__(self, config, *, transport=None):
        self.config = config
        disable_transport_logging()
        self.client = httpx.AsyncClient(transport=transport, timeout=config.provider_timeout_seconds,
            trust_env=False, follow_redirects=False, limits=httpx.Limits(max_connections=2, max_keepalive_connections=1))

    async def close(self):
        await self.client.aclose()

    async def _send(self, suffix, payload, key, streaming=False):
        request = self.client.build_request('POST', BASE + suffix, content=p.encode(payload),
            headers={'x-goog-api-key': key, 'content-type': 'application/json'})
        try:
            response = await self.client.send(request, stream=streaming)
            if response.status_code != 200:
                await response.aclose()
                raise BetaError(Code.UPSTREAM, 502)
            return response
        except httpx.TimeoutException:
            raise BetaError(Code.TIMEOUT, 504) from None
        except httpx.HTTPError:
            raise BetaError(Code.UPSTREAM, 502) from None
        finally:
            request.headers.pop('x-goog-api-key', None)

    async def _json(self, response):
        data = bytearray()
        try:
            async for chunk in response.aiter_bytes():
                data.extend(chunk)
                if len(data) > self.config.maximum_response_bytes:
                    raise BetaError(Code.UPSTREAM, 502)
            import json
            return json.loads(data)
        except BetaError:
            raise
        except httpx.TimeoutException:
            raise BetaError(Code.TIMEOUT, 504) from None
        except Exception:
            raise BetaError(Code.UPSTREAM, 502) from None
        finally:
            await response.aclose()

    async def count(self, native, key):
        response = await self._send(':countTokens', {'generateContentRequest': {'model': 'models/' + p.MODEL, **native}}, key, True)
        value = await self._json(response)
        try:
            return p.integer(value['totalTokens'], zero=False)
        except Exception:
            raise BetaError(Code.ACCOUNTING, 502) from None

    async def generate(self, native, key, stream):
        start = time.perf_counter()
        response = await self._send(':streamGenerateContent?alt=sse' if stream else ':generateContent', native, key, True)
        ttft = None
        try:
            if stream:
                parser = p.SSE()
                size = 0
                async for chunk in response.aiter_bytes():
                    size += len(chunk)
                    if size > self.config.maximum_response_bytes:
                        raise BetaError(Code.UPSTREAM, 502)
                    parser.feed(chunk)
                    if ttft is None and parser.text:
                        ttft = (time.perf_counter() - start) * 1000
                parser.finish()
                text, counts, model = parser.text, parser.counts, parser.model
            else:
                value = await self._json(response)
                text, done = p.candidate(value, final=True)
                counts, model = p.usage(value), p.model_id(value['modelVersion'])
            return text, counts, model, ttft, (time.perf_counter() - start) * 1000
        except BetaError:
            raise
        except httpx.TimeoutException:
            raise BetaError(Code.TIMEOUT, 504) from None
        except Exception:
            raise BetaError(Code.UPSTREAM, 502) from None
        finally:
            await response.aclose()
