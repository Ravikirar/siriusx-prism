"""Inception response adapter over the existing RC1 ProviderHTTP transport."""
import json
from time import perf_counter

import httpx
from siriusx_beta2.errors import BetaError, Code
from siriusx_optimizer.gateway.providers import ProviderHTTP, ProviderRoute
from siriusx_optimizer.gateway.security import GatewayCode, GatewayError

from .adapter import ENDPOINT, MODEL, PROVIDER


class InceptionProvider:
    def __init__(self, *, transport=None, timeout_seconds=30):
        self.route = ProviderRoute(provider=PROVIDER, model=MODEL, endpoint=ENDPOINT)
        self.http = ProviderHTTP(timeout_seconds=timeout_seconds, transport=transport)
        self.last_stage = 'NOT_STARTED'

    async def close(self):
        # ProviderHTTP owns only per-request clients and closes each exchange.
        pass

    async def generate(self, body, key):
        started = perf_counter()
        exchange = None
        try:
            wire = json.dumps(body, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")
            self.last_stage = 'CONNECTION_OR_RESPONSE_HEADERS'
            exchange = await self.http.open(self.route, wire, "Bearer " + key, stream=False)
            self.last_stage = 'RESPONSE_BODY'
            if exchange.response.status_code != 200:
                raise BetaError(Code.UPSTREAM, 502, provider_status=exchange.response.status_code)
            data = bytearray()
            async for chunk in exchange.response.aiter_bytes():
                data.extend(chunk)
                if len(data) > 65536:
                    raise BetaError(Code.UPSTREAM, 502)
            value = json.loads(data)
            self.last_stage = 'RESPONSE_VALIDATION'
            if (type(value) is not dict or value.get("model") != MODEL or
                    type(value.get("choices")) is not list or len(value["choices"]) != 1):
                raise ValueError
            choice = value["choices"][0]
            if (type(choice) is not dict or type(choice.get("message")) is not dict or
                    type(choice["message"].get("content")) is not str or
                    not choice["message"]["content"] or choice.get("finish_reason") != "stop"):
                raise ValueError
            usage = value.get("usage")
            if usage is not None and (type(usage) is not dict or any(
                    type(usage.get(name)) is not int or not 0 <= usage[name] <= 10000000
                    for name in ("prompt_tokens", "completion_tokens", "total_tokens")) or
                    usage["prompt_tokens"] + usage["completion_tokens"] != usage["total_tokens"]):
                raise ValueError
            self.last_stage = 'COMPLETE'
            return choice["message"]["content"], usage, MODEL, (perf_counter()-started)*1000
        except GatewayError as error:
            if error.code is GatewayCode.UPSTREAM_TIMEOUT:
                raise BetaError(Code.TIMEOUT, 504) from None
            raise BetaError(Code.UPSTREAM, 502) from None
        except BetaError:
            raise
        except httpx.TimeoutException:
            raise BetaError(Code.TIMEOUT, 504) from None
        except Exception:  # noqa: BLE001 - never expose response content or secrets
            raise BetaError(Code.UPSTREAM, 502) from None
        finally:
            if exchange is not None:
                await exchange.aclose()
