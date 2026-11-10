"""Only the Inception owner provider and schema journal differ from Beta.7."""
from siriusx_beta2.errors import BetaError, Code
from siriusx_beta7.deadlines import DEFAULT_DEADLINES, OwnerDeadlines
from siriusx_beta7.service import GeminiOwnerService
from siriusx_beta7.service import InceptionOwnerService as Beta7InceptionOwnerService

from .diagnostics import DiagnosticJournal
from .provider import InceptionOwnerProvider
from .response import ResponseValidationError


class InceptionOwnerService(Beta7InceptionOwnerService):
    def __init__(self, directory, *, client_ids, admin_token=None, provider=None,
                 supervisor=None, provider_key=None, deadlines: OwnerDeadlines = DEFAULT_DEADLINES):
        selected = provider or InceptionOwnerProvider(deadlines=deadlines)
        super().__init__(directory, client_ids=client_ids, admin_token=admin_token,
            provider=selected, supervisor=supervisor, provider_key=provider_key,
            deadlines=deadlines)
        self.validation_journal = DiagnosticJournal(self.directory / 'response-validation-beta8.jsonl')

    async def run_owner(self, request_id, client_id, original, bypass, disconnected):
        try:
            return await super().run_owner(request_id, client_id, original, bypass, disconnected)
        except ResponseValidationError as error:
            try:
                self.validation_journal.write(request_id, client_id, error.diagnostic)
            except Exception:  # noqa: BLE001 - fail closed if metadata audit cannot persist
                self.controls.set(shutdown=True)
                raise BetaError(Code.INTERNAL, 500) from None
            raise


__all__ = ['GeminiOwnerService', 'InceptionOwnerService']
