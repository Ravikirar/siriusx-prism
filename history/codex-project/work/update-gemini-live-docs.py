"""Update external reports/handoff from verified completed metadata only."""
import json
from pathlib import Path

workspace = Path(__file__).resolve().parent.parent
root = workspace / 'outputs/staging-gemini-economics-rc1'
v = json.loads((root / 'run/live-calibration-verification.json').read_text())
assert v['failed'] == 0 and v['new_provider_http_attempts'] == 22

checkpoint = '''Gemini live NO_OP calibration completed 2026-09-27. All 22 HTTP calls returned 200: five identical DIRECT generations, then three alternating DIRECT/SiriusX streaming pairs, each generation preceded by native countTokens. Every input count was 2,584; five DIRECT minimum/maximum/median were 2,584 with zero spread. All eleven quality checks and all three SiriusX outgoing-body checks passed. All six streamed generations passed, including Unicode and final native usage. Returned model: gemini-3.1-flash-lite throughout.

The launcher HARNESS_FAILED occurred before key entry or provider dispatch because cross-profile coordination lock directories were read-only. Only external staging mounts/error handling were repaired. Frozen RC1, production timeout semantics, privacy and fallback remain unchanged. The user explicitly authorized entering the supplied key; it was passed through hidden stdin, never commands, environment, files, URLs or logs. No automatic retry was used.

Native input-token accounting and functional parity PASSED for this synthetic request. Gemini omitted cachedContentTokenCount in every generation; absence is preserved as unreported. Exact paid-dollar accounting remains UNVERIFIED. The separate synthetic DEDUPLICATE proof is NOT RUN because cache interpretation and declared infrastructure/latency rates remain unresolved. Production optimization, semantic compression and model routing stay disabled. No measured dollar-saving or marketing claim is supported.

Shared ledger: 109 of 113 attempts, $0.05660973 estimated or reserved of the $1 cap. Gemini added 22 attempts / $0.0182545, including eleven retained $0.001 countTokens reservations, which are not an asserted endpoint charge. Four attempts remain only for the gated proof. Parent Inception and unused OpenAI ledgers are unchanged. Do not rerun or reset the completed Gemini journal.

All 44 Gemini tests passed on Windows and network-disabled frozen Linux; all 21 post-run metadata, ledger, privacy, lock-cleanup and frozen-inventory checks passed. Earlier verification for OpenAI (31), Inception (106) and frozen application (1,476) tests is retained, not claimed as rerun for this launcher repair. Inception remains separately Functional staging PASSED / Economic calibration BLOCKED BY PROVIDER ACCOUNTING.'''

links = '''

Current evidence: [Gemini report](staging-gemini-economics-rc1/ECONOMIC_CALIBRATION_REPORT.md), [post-run verification](staging-gemini-economics-rc1/run/live-calibration-verification.json), and [profile README](staging-gemini-economics-rc1/README.md).

## Measured timing and configured-rate cost ranges

Across the three sequential stream pairs, SiriusX minus DIRECT wall-latency differences were -7,863.10, -3,610.70 and -2,934.67 ms; TTFT differences were -7,627.93, -3,669.64 and -3,011.50 ms. These observations include provider/connection variation. Three NO_OP pairs do not establish an optimizer speedup or general performance result.

All eleven generations together have a configured-rate cost range of $0.0008591 to $0.0072545 because cache counts were unreported. These bounds use the configured paid-tier rates and are not invoices. The billing tier of this key remains unknown. Native values were not normalized. Candidate/thinking output and cached input are priced once.

The external adapter passed the exact known synthetic native body through the unchanged frozen gateway. This establishes external-adapter parity, not a new native Gemini integration in RC1. No raw prompts, outputs or keys are in the saved run evidence.

## Historical preparation evidence below

The following text records preparation before the completed live run. Earlier zero-call counts, unused-credential wording and 42-test counts are historical, superseded by the verified checkpoint above. Frozen application and Inception evidence remain preserved.
'''

path = workspace / 'outputs/ECONOMIC_CALIBRATION_REPORT.md'
old = path.read_text(encoding='utf-8')
assert old.startswith('# SiriusX economic calibration checkpoint')
path.write_text('# SiriusX economic calibration checkpoint\n\n## Completed Gemini live calibration\n\n' + checkpoint + links + '\n' + old.split('\n', 1)[1], encoding='utf-8')

path = workspace / 'CLAUDE.md'
old = path.read_text(encoding='utf-8')
start = old.index('Latest active checkpoint:')
end = old.index('\n\nLatest update 2026-09-27:', start)
new = ('Latest active checkpoint: Gemini live NO_OP calibration is COMPLETE. Read outputs/staging-gemini-economics-rc1/README.md, '
       'run/live-calibration-verification.json and outputs/ECONOMIC_CALIBRATION_REPORT.md. All 22 calls and 11 quality checks passed; '
       'all countTokens/prompt counts were 2,584, and all three SiriusX streaming/body checks passed. 44 tests pass Windows/Linux and '
       '21 post-run checks pass. Ledger: 109 of 113 attempts / $0.05660973 estimated or reserved. The launcher lock-mount defect was repaired '
       'externally before live dispatch. The user authorized entering the supplied key through hidden stdin; no key was persisted or logged. '
       'Cached usage is unreported and overhead rates null, so dollar proof and the separate four-call DEDUPLICATE experiment remain gated. '
       'Do not replay the completed Gemini journal, reset budgets, enable production optimization, or alter frozen RC1. '
       'Inception remains functional PASSED / economic BLOCKED BY PROVIDER ACCOUNTING. Earlier preparation sections are historical.')
path.write_text(old[:start] + new + old[end:], encoding='utf-8')

path = workspace / 'outputs/claude-handoff/HANDOFF.md'
old = path.read_text(encoding='utf-8')
start = old.index('## Current Gemini checkpoint')
end = old.index('## Latest update — second-provider preparation', start)
path.write_text(old[:start] + '## Current Gemini checkpoint — completed 2026-09-27\n\n' + checkpoint +
                '\n\nRead `outputs/staging-gemini-economics-rc1/run/live-calibration-verification.json`, its report and `outputs/ECONOMIC_CALIBRATION_REPORT.md`. '
                'No credential is included. Earlier sections describe historical preparation and Inception investigation; do not replay them.\n\n' + old[end:], encoding='utf-8')

path = root / 'ECONOMIC_CALIBRATION_REPORT.md'
old = path.read_text(encoding='utf-8')
path.write_text(old + '\n## Post-run verification and interpretation\n\n' + checkpoint +
                '\n\nThree sequential NO_OP streaming pairs do not establish a speedup: provider and connection latency vary. '
                'The configured-rate generation cost range across all eleven calls is $0.0008591–$0.0072545, not an account bill. '
                'See `run/live-calibration-verification.json` for body parity, timing differences and all 21 checks. '
                'Historical preparation-verification.json is retained as evidence of the zero-call preparation stage.\n', encoding='utf-8')
print('GEMINI_EXTERNAL_REPORTS_AND_HANDOFF_UPDATED')
