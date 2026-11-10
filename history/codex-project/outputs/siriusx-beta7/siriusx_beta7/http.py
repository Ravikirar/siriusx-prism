"""Existing RC1 ProviderHTTP with owner-only phase timeouts."""
import anyio
import httpx
from siriusx_beta2.errors import BetaError, Code
from siriusx_optimizer.gateway.async_transport import ApprovedAsyncTransport
from siriusx_optimizer.gateway.providers import ProviderHTTP, UpstreamExchange
from siriusx_optimizer.gateway.security import disable_transport_logging

from .deadlines import DEFAULT_DEADLINES, OwnerDeadlines, await_headers


class OwnerProviderHTTP(ProviderHTTP):
    def __init__(self, *, deadlines: OwnerDeadlines = DEFAULT_DEADLINES, transport=None):
        self.deadlines = deadlines
        super().__init__(timeout_seconds=deadlines.response_header_seconds, transport=transport)

    async def open(self, route, body, authorization, *, stream):
        disable_transport_logging()
        if self.transport is not None and type(self.transport) not in (httpx.AsyncHTTPTransport, ApprovedAsyncTransport):
            raise BetaError(Code.UPSTREAM, 502)
        client = httpx.AsyncClient(transport=self.transport,
            timeout=self.deadlines.httpx_timeout(), trust_env=False, follow_redirects=False)
        outbound = client.build_request('POST', route.endpoint, content=body, headers={
            'authorization': authorization, 'content-type': 'application/json',
            'accept-encoding': 'identity',
            'accept': 'text/event-stream' if stream else 'application/json'})
        response = None
        try:
            response = await await_headers(client, outbound, self.deadlines)
            if not 200 <= response.status_code < 300:
                raise BetaError(Code.UPSTREAM, 502, provider_status=response.status_code)
            return UpstreamExchange(response=response, client=client)
        finally:
            if response is None or not 200 <= response.status_code < 300:
                outbound.headers.pop('authorization', None)
                client.cookies.clear()
                with anyio.CancelScope(shield=True):
                    if response is not None:
                        try:
                            await response.aclose()
                        except Exception:  # noqa: BLE001, S110 - preserve timeout; close best-effort
                            pass
                    try:
                        await client.aclose()
                    except Exception:  # noqa: BLE001, S110 - preserve timeout; close best-effort
                        pass
