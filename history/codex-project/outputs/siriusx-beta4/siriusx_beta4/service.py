"""Private-user tenancy on the pinned Beta.3 optimizer and safety path."""
from uuid import UUID

from siriusx_beta2.errors import BetaError, Code
from siriusx_beta3.service import OwnerService

from .ops import MetadataJournal, billing_record


class PrivateBetaService(OwnerService):
    def __init__(self, directory, *, client_ids, provider=None, supervisor=None, provider_key=None):
        clients = tuple(client_ids)
        try:
            if not 1 <= len(clients) <= 32 or len(set(clients)) != len(clients):
                raise ValueError
            if any(type(client) is not str or str(UUID(client)) != client for client in clients):
                raise ValueError
        except (TypeError, ValueError):
            raise ValueError('BETA4_CLIENT_ALLOWLIST_INVALID') from None
        self.allowed_clients = frozenset(clients)
        super().__init__(directory, owner_client_id=clients[0], provider=provider,
                         supervisor=supervisor, provider_key=provider_key)
        self.billing_journal = MetadataJournal(self.directory / 'billing-beta4.jsonl', billing=True)
        self.ops_journal = MetadataJournal(self.directory / 'ops-beta4.jsonl', billing=False)

    def _guard(self, client_id, _case='OWNER'):
        flags = self.controls.check(require_live=True)
        self.parent_ledger.check()
        entries = self.auth._read()
        if (client_id not in self.allowed_clients or client_id not in entries
                or entries[client_id]['revoked']):
            raise BetaError(Code.AUTH_REQUIRED, 401)
        if self.breaker.open:
            raise BetaError(Code.UPSTREAM, 503)
        return flags

    async def run_owner(self, request_id, client_id, original, bypass, disconnected):
        result = await super().run_owner(request_id, client_id, original, bypass, disconnected)
        self.billing_journal.write(billing_record(request_id, client_id, result[1]))
        return result
