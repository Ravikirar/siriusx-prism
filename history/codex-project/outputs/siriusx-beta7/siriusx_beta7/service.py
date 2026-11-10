"""Beta.7 deadline overrides for both unchanged owner policy paths."""
import asyncio
from typing import cast

from siriusx_beta2.errors import BetaError, Code
from siriusx_beta2_stage7 import native_protocol, prism_gemini38_profile
from siriusx_beta2_stage7.accounting import NativeSpendLedger
from siriusx_beta4.ops import event
from siriusx_beta5.service import FreeBetaService
from siriusx_beta6.adapter import ENDPOINT
from siriusx_beta6.service import InceptionOwnerService as Beta6InceptionOwnerService

from .deadlines import DEFAULT_DEADLINES, OwnerDeadlines, UpstreamPhaseTimeout
from .providers import GeminiOwnerProvider, InceptionOwnerProvider


class GeminiOwnerService(FreeBetaService):
    def __init__(self, directory, *, client_ids, admin_token=None, provider=None,
                 supervisor=None, provider_key=None, deadlines: OwnerDeadlines = DEFAULT_DEADLINES):
        self.owner_deadlines = deadlines
        selected = provider or GeminiOwnerProvider(prism_gemini38_profile.LIMITS,
            base=prism_gemini38_profile.BASE, protocol=native_protocol, deadlines=deadlines)
        super().__init__(directory, client_ids=client_ids, admin_token=admin_token,
            provider=selected, supervisor=supervisor, provider_key=provider_key)

    async def _native_call(self, request_id, client_id, case, endpoint, bound,
                           operation, disconnected):
        was_open = self.breaker.open
        try:
            self._guard(client_id, case)
            if await disconnected():
                raise BetaError(Code.CLIENT_DISCONNECTED, 499)
            cast(NativeSpendLedger, self.ledger).reserve_native(request_id, endpoint, bound)
            self._guard(client_id, case)

            async def guarded():
                self._guard(client_id, case)
                return await operation()

            try:
                result = await self.observe(asyncio.wait_for(guarded(),
                    self.owner_deadlines.total_seconds), disconnected)
            except BetaError as error:
                if error.provider_status is not None:
                    self.breaker.record(error.provider_status)
                elif error.code in {Code.TIMEOUT, Code.UPSTREAM}:
                    self.breaker.record_transport_failure()
                raise
            except TimeoutError:
                self.breaker.record_transport_failure()
                raise UpstreamPhaseTimeout('TOTAL_REQUEST_TIMEOUT') from None
            self.breaker.record(200)
            return result
        finally:
            if not was_open and self.breaker.open:
                try:
                    self.breaker_journal.write(event(request_id, client_id, http_status=503,
                        reason_code=Code.UPSTREAM.value))
                except Exception:  # noqa: BLE001 - unchanged fail-closed audit rule
                    self.controls.set(shutdown=True)
                    raise BetaError(Code.INTERNAL, 500) from None


class InceptionOwnerService(Beta6InceptionOwnerService):
    def __init__(self, directory, *, client_ids, admin_token=None, provider=None,
                 supervisor=None, provider_key=None, deadlines: OwnerDeadlines = DEFAULT_DEADLINES):
        self.owner_deadlines = deadlines
        selected = provider or InceptionOwnerProvider(deadlines=deadlines)
        super().__init__(directory, client_ids=client_ids, admin_token=admin_token,
            provider=selected, supervisor=supervisor, provider_key=provider_key)

    async def _inception_call(self, request_id, client_id, body, disconnected):
        self._guard(client_id)
        if await disconnected():
            raise BetaError(Code.CLIENT_DISCONNECTED, 499)
        self.ledger.reserve_inception(request_id, ENDPOINT)
        self._guard(client_id)

        async def guarded():
            self._guard(client_id)
            return await self.provider.generate(body, self._provider_key)

        was_open = self.breaker.open
        try:
            result = await self.observe(asyncio.wait_for(guarded(),
                self.owner_deadlines.total_seconds), disconnected)
        except BetaError as error:
            if error.provider_status is not None:
                self.breaker.record(error.provider_status)
            elif error.code in {Code.TIMEOUT, Code.UPSTREAM}:
                self.breaker.record_transport_failure()
            raise
        except TimeoutError:
            self.breaker.record_transport_failure()
            raise UpstreamPhaseTimeout('TOTAL_REQUEST_TIMEOUT') from None
        else:
            self.breaker.record(200)
            return result
        finally:
            if not was_open and self.breaker.open:
                try:
                    self.breaker_journal.write(event(request_id, client_id, http_status=503,
                        reason_code=Code.UPSTREAM.value))
                except Exception:  # noqa: BLE001 - unchanged fail-closed audit rule
                    self.controls.set(shutdown=True)
                    raise BetaError(Code.INTERNAL, 500) from None
