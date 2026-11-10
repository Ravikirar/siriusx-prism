"""Beta.7 Inception transport with one bounded response normalizer."""
import json
from time import perf_counter

from siriusx_beta2.errors import BetaError, Code
from siriusx_beta7.deadlines import read_body
from siriusx_beta7.providers import (
    InceptionOwnerProvider as Beta7InceptionOwnerProvider,
)

from .response import ResponseValidationError, invalid_json, normalize


def _unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('duplicate JSON member')
        result[key] = value
    return result


def _nonfinite(_value):
    raise ValueError('non-finite JSON number')


class InceptionOwnerProvider(Beta7InceptionOwnerProvider):
    async def generate(self, body, key):
        started = perf_counter()
        exchange = None
        try:
            wire = json.dumps(body, ensure_ascii=False, separators=(',', ':'),
                allow_nan=False).encode('utf-8')
            self.last_stage = 'CONNECTION_OR_RESPONSE_HEADERS'
            exchange = await self.http.open(self.route, wire, 'Bearer ' + key, stream=False)
            self.last_stage = 'RESPONSE_BODY'
            raw = await read_body(exchange.response, 65536, self.deadlines)
            self.last_stage = 'RESPONSE_VALIDATION'
            try:
                data = json.loads(raw, object_pairs_hook=_unique_pairs,
                    parse_constant=_nonfinite)
            except (ValueError, UnicodeError):
                invalid_json()
            text, usage, model = normalize(data)
            self.last_stage = 'COMPLETE'
            return text, usage, model, (perf_counter() - started) * 1000
        except BetaError:
            raise
        except Exception:  # noqa: BLE001 - provider content must not reach exception text
            raise BetaError(Code.UPSTREAM, 502) from None
        finally:
            if exchange is not None:
                await exchange.aclose()


__all__ = ['InceptionOwnerProvider', 'ResponseValidationError']
