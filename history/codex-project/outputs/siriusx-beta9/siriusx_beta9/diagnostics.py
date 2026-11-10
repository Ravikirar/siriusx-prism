"""Metadata-only Beta.9 diagnostics, including output-budget exhaustion."""
import json
from dataclasses import replace
from pathlib import Path

from siriusx_beta8.diagnostics import DiagnosticJournal as Beta8Journal
from siriusx_beta8.response import Diagnostic


class DiagnosticJournal(Beta8Journal):
    def write(self, request_id, client_id, diagnostic: Diagnostic):
        if diagnostic.validation_code != 'OUTPUT_BUDGET_EXHAUSTED':
            return super().write(request_id, client_id, diagnostic)
        # Beta.8's closed journal schema deliberately does not accept new
        # codes. Record the safe path/type there, and an independent bounded
        # code-only marker in Beta.9's local metadata log.
        super().write(request_id, client_id,
            replace(diagnostic, validation_code='RESPONSE_SCHEMA_MISMATCH'))
        marker = self.path.with_name('output-budget-beta9.jsonl')
        row = {'code': 'OUTPUT_BUDGET_EXHAUSTED', 'request_id': request_id,
               'client_id': client_id}
        with marker.open('a', encoding='ascii') as stream:
            stream.write(json.dumps(row, separators=(',', ':')) + '\n')

    def budget_count(self):
        marker = self.path.with_name('output-budget-beta9.jsonl')
        if not Path(marker).exists():
            return 0
        return sum(1 for _ in marker.open(encoding='ascii'))
