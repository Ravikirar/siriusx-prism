"""Owner-only Gemini economic test, reusing the qualified process-isolated path."""
from siriusx_beta7.deadlines import DEFAULT_DEADLINES, OwnerDeadlines
from siriusx_beta7.service import GeminiOwnerService as Beta7GeminiOwnerService

from .ledger import OwnerNativeSpendLedger


class GeminiOwnerService(Beta7GeminiOwnerService):
    def __init__(self, directory, *, client_ids, admin_token=None, provider=None,
                 supervisor=None, provider_key=None,
                 deadlines: OwnerDeadlines = DEFAULT_DEADLINES):
        owners = tuple(client_ids)
        if len(owners) != 1:
            raise ValueError('BETA11_OWNER_ONLY')
        super().__init__(directory, client_ids=owners, admin_token=admin_token,
            provider=provider, supervisor=supervisor, provider_key=provider_key,
            deadlines=deadlines)
        self.ledger = OwnerNativeSpendLedger(self.directory / 'spend.sqlite3', self.config)

