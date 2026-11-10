"""Keep owner request semantics; select documented no-reasoning mode upstream."""
import json
from time import perf_counter

from siriusx_beta2.errors import BetaError, Code
from siriusx_beta7.deadlines import read_body
from siriusx_beta8.provider import InceptionOwnerProvider as Beta8Provider
from siriusx_beta8.provider import _nonfinite, _unique_pairs
from siriusx_beta8.response import ResponseValidationError, invalid_json

from .response import normalize


class InceptionOwnerProvider(Beta8Provider):
    async def generate(self, body, key):
        # Mercury 2.5 counts hidden reasoning against max_completion_tokens.
        # A live 512-token owner request ended with length and null content.
        # This owner route supports concise answers, so use the documented
        # instant mode instead of silently increasing the billable token bound.
        wire = {**body, 'reasoning_effort': 'instant'}
        started = perf_counter()
        exchange = None
        try:
            payload = json.dumps(wire, ensure_ascii=False, separators=(',', ':'),
                allow_nan=False).encode('utf-8')
            self.last_stage = 'CONNECTION_OR_RESPONSE_HEADERS'
            exchange = await self.http.open(self.route, payload, 'Bearer ' + key, stream=False)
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
        except ResponseValidationError:
            raise
        except BetaError:
            raise
        except Exception:  # noqa: BLE001 - no provider content in errors
            raise BetaError(Code.UPSTREAM, 502) from None
        finally:
            if exchange is not None:
                await exchange.aclose()
