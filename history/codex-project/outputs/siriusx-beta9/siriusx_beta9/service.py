"""Beta.8 safety stack with only the documented Inception generation mode changed."""
from siriusx_beta7.deadlines import DEFAULT_DEADLINES, OwnerDeadlines
from siriusx_beta8.service import InceptionOwnerService as Beta8Service

from .diagnostics import DiagnosticJournal
from .provider import InceptionOwnerProvider


class InceptionOwnerService(Beta8Service):
    def __init__(self, directory, *, client_ids, admin_token=None, provider=None,
                 supervisor=None, provider_key=None,
                 deadlines: OwnerDeadlines = DEFAULT_DEADLINES):
        super().__init__(directory, client_ids=client_ids, admin_token=admin_token,
            provider=provider or InceptionOwnerProvider(deadlines=deadlines),
            supervisor=supervisor, provider_key=provider_key, deadlines=deadlines)
        self.validation_journal = DiagnosticJournal(self.directory / 'response-validation-beta9.jsonl')
