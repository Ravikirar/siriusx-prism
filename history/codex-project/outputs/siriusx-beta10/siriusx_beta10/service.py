"""Owner-only Beta.9 service with a usable, shared-bound reservation ledger."""
from siriusx_beta7.deadlines import DEFAULT_DEADLINES, OwnerDeadlines
from siriusx_beta9.service import InceptionOwnerService as Beta9Service

from .ledger import OwnerSpendLedger


class InceptionOwnerService(Beta9Service):
    def __init__(self, directory, *, client_ids, admin_token=None, provider=None,
                 supervisor=None, provider_key=None,
                 deadlines: OwnerDeadlines = DEFAULT_DEADLINES):
        owners = tuple(client_ids)
        if len(owners) != 1:
            raise ValueError('BETA10_OWNER_ONLY')
        super().__init__(directory, client_ids=owners, admin_token=admin_token,
            provider=provider, supervisor=supervisor, provider_key=provider_key,
            deadlines=deadlines)
        self.ledger = OwnerSpendLedger(self.directory / 'spend.sqlite3', self.config)
