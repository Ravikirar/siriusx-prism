"""Invited-user controls layered on the qualified Beta.4 gateway."""
import hmac
import re

from siriusx_beta2.errors import BetaError, Code
from siriusx_beta4.ops import event, summary
from siriusx_beta4.service import PrivateBetaService

from .ledger import TenantSpendLedger


class FreeBetaService(PrivateBetaService):
    def __init__(self, directory, *, client_ids, admin_token=None, provider=None,
                 supervisor=None, provider_key=None):
        clients = tuple(client_ids)
        if len(clients) > 5:
            raise ValueError('BETA5_COHORT_LIMIT')
        if admin_token is not None and (type(admin_token) is not str or
                re.fullmatch(r'[A-Za-z0-9_-]{43,128}', admin_token) is None):
            raise ValueError('BETA5_ADMIN_AUTH_INVALID')
        super().__init__(directory, client_ids=clients, provider=provider,
                         supervisor=supervisor, provider_key=provider_key)
        self.ledger = TenantSpendLedger(self.directory / 'spend.sqlite3', self.config)
        self._admin_token = admin_token
        self.breaker_journal = type(self.ops_journal)(self.directory / 'breaker-beta5.jsonl',
                                                       billing=False)

    def authorize_admin(self, request):
        headers = request.headers.getlist('authorization')
        if (self._admin_token is None or request.url.query or len(headers) != 1
                or len(headers[0]) > 180 or not headers[0].startswith('Bearer ')
                or not hmac.compare_digest(headers[0][7:], self._admin_token)):
            raise BetaError(Code.AUTH_REQUIRED, 401)
        self.controls.check()

    async def run_owner(self, request_id, client_id, original, bypass, disconnected):
        with self.ledger.bind(client_id):
            return await super().run_owner(request_id, client_id, original, bypass, disconnected)

    async def _native_call(self, request_id, client_id, case, endpoint, bound,
                           operation, disconnected):
        was_open = self.breaker.open
        try:
            return await super()._native_call(request_id, client_id, case, endpoint,
                                               bound, operation, disconnected)
        finally:
            if not was_open and self.breaker.open:
                try:
                    self.breaker_journal.write(event(request_id, client_id, http_status=503,
                        reason_code=Code.UPSTREAM.value))
                except Exception:  # noqa: BLE001 - fail closed on audit failure
                    self.controls.set(shutdown=True)
                    raise BetaError(Code.INTERNAL, 500) from None

    def admin_metadata(self):
        entries = self.auth._read()
        users = [client for client in sorted(self.allowed_clients)
                 if client in entries and not entries[client]['revoked']]
        rows = self.journal.records()
        events = self.ops_journal.records()
        billing = self.billing_journal.records()
        metrics = summary(rows, events, billing)
        metrics.update({'active_beta_users': len(users), 'user_ids': users,
            'optimized': sum(row['strategy'] == 'DEDUPLICATE' for row in rows),
            'stop': sum(row['reason_code'] in {Code.PRIVACY.value, Code.ROUTE.value,
                        Code.QUALITY.value, Code.ACCOUNTING.value} for row in events),
            'provider_spend_estimated_usd': metrics['estimated_provider_cost_usd'],
            'circuit_breaker_events': len(self.breaker_journal.records()),
            'circuit_breaker_open': self.breaker.open,
            'shared_spend_reservation': self.ledger.snapshot(),
            'users': [self.ledger.tenant_snapshot(client) for client in users]})
        return metrics

    async def close(self):
        self._admin_token = None
        await super().close()
