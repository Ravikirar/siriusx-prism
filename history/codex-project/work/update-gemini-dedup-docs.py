"""Refresh external handoff and top-level report from verified live results."""
import json
from decimal import Decimal
from pathlib import Path

workspace = Path(__file__).resolve().parent.parent
root = workspace / 'outputs/staging-gemini-dedup-rc1'
v = json.loads((root / 'run/final-verification.json').read_text())
state = json.loads((root / 'run/state.json').read_text())
assert not v['failed'] and state['status'] == 'COMPLETE'
best = max(state['results'], key=lambda r: Decimal(r['provider_gross_saving_usd']))

checkpoint = (
    'The nine-case Gemini DEDUPLICATE study completed 2026-09-27. All nine DIRECT/SiriusX pairs passed native countTokens/input '
    'accounting, structured-output quality, numeric/negation/constraint checks, source and unique-evidence preservation, tool-chain/schema '
    'integrity and unchanged system prefixes. All 36 HTTP calls returned 200 with zero retries. Only the external synthetic adapter invoked '
    'the real frozen planner and DEDUPLICATE executor; frozen RC1 and its normal NO_OP gateway remain unchanged. '
    'Semantic compression, model routing and public deployment remain disabled.\n\n'
    f'Best representative: {best["case"]}, {best["original_input_tokens"]:,} → {best["forwarded_input_tokens"]:,} native input tokens; '
    f'{best["tokens_removed"]:,} removed ({Decimal(best["token_reduction_percent"]):.4f}%). '
    f'Provider gross saving: ${best["provider_gross_saving_usd"]} ({Decimal(best["provider_gross_saving_percent"]):.4f}%) '
    'verified from measured native usage at configured uncached input/output prices. This is not a reconciled bill or proof of cache misses. '
    f'Modelled execution cost: ${best["execution_cost_usd"]}; modelled net at the explicit $0/added-second sensitivity: '
    f'${best["latency_sensitivity"][0]["modelled_net_saving_usd"]}. The four latency valuations are sensitivity scenarios, '
    'not measured customer values. Cache economics and account billing remain UNVERIFIED.\n\n'
    f'Shared ledger: {v["cumulative_attempts"]} of 145 attempts / ${v["cumulative_charged_or_reserved_usd"]} estimated or reserved '
    'within the $1 cap. This study adds 36 attempts to the preserved 109-attempt parent checkpoint. All 18 countTokens reservations '
    'remain retained pending billing evidence. No live attempts remain under the current limit; do not replay or reset journals. '
    'Read outputs/STAGING_BUDGET_LEDGER.json rather than using an older parent snapshot as the total.\n\n'
    f'All 214 external Windows tests passed (new study 33, Gemini calibration 44, OpenAI 31, Inception 106), '
    f'all 33 new study tests passed in network-disabled frozen Linux, and all {v["passed"]} final checks passed. '
    'The earlier 1,476 passing frozen application tests are retained with unchanged verified source; they were not represented as rerun '
    'for this external study. Inception remains separately functional PASSED / economic BLOCKED BY PROVIDER ACCOUNTING. '
    'No credential, raw prompt or raw response is retained in study metadata.')

summary = '# SiriusX Prism — first deterministic economic proof\n\n' + checkpoint + '\n\n'
summary += '| Case | Native input before | Native input after | Input removed % | Verified gross at configured rates USD | Gross % | Quality |\n'
summary += '|---|---:|---:|---:|---:|---:|---|\n'
for r in state['results']:
    summary += (f'| {r["case"]} | {r["original_input_tokens"]} | {r["forwarded_input_tokens"]} | '
        f'{Decimal(r["token_reduction_percent"]):.4f} | {r["provider_gross_saving_usd"]} | '
        f'{Decimal(r["provider_gross_saving_percent"]):.4f} | PASS |\n')
summary += ('\nActual provider sizes exceed the approximate local 5K/20K/50K heuristic buckets. '
            'Those native counts are reported directly; no paid call was repeated to force a target size or a preferred timing. '
            'Each pair has a unique nonce and early prefix divergence to mitigate cache reuse, but absent cache metadata does not prove misses.\n\n'
            '[Full proof, benchmarks and sensitivity](staging-gemini-dedup-rc1/ECONOMIC_PROOF_REPORT.md) · '
            '[Final verification](staging-gemini-dedup-rc1/run/final-verification.json) · '
            '[Shared budget](STAGING_BUDGET_LEDGER.json) · '
            '[Study method](staging-gemini-dedup-rc1/README.md)\n')

path = workspace / 'outputs/ECONOMIC_CALIBRATION_REPORT.md'
old = path.read_text(encoding='utf-8')
path.write_text(summary + '\n## Historical checkpoints below\n\n'
                'The following preparation and NO_OP-only checkpoints are preserved history and superseded for current totals/gates.\n\n' + old,
                encoding='utf-8')

path = workspace / 'CLAUDE.md'
old = path.read_text(encoding='utf-8')
start = old.index('Latest active checkpoint:')
end = old.index('\n\nLatest update 2026-09-27:', start)
path.write_text(old[:start] + 'Latest active checkpoint: ' + checkpoint + '\n\nRead outputs/staging-gemini-dedup-rc1/README.md, '
    'ECONOMIC_PROOF_REPORT.md, run/final-verification.json and outputs/ECONOMIC_CALIBRATION_REPORT.md. '
    'The user explicitly superseded the older missing-cache/overhead gate for deterministic configured-rate gross-saving measurements '
    'and authorized 145 attempts. Missing cache data still does not justify actual invoice savings. '
    'Do not infer that this narrow synthetic result enables production optimization or general prompt removal. '
    'Earlier preparation sections are historical.' + old[end:], encoding='utf-8')

path = workspace / 'outputs/claude-handoff/HANDOFF.md'
old = path.read_text(encoding='utf-8')
start = old.index('## Current Gemini checkpoint')
end = old.index('## Latest update — second-provider preparation', start)
path.write_text(old[:start] + '## Current Gemini checkpoint — deterministic economic proof complete\n\n' + checkpoint +
    '\n\nRead `outputs/staging-gemini-dedup-rc1/ECONOMIC_PROOF_REPORT.md`, its `run/final-verification.json`, '
    '`outputs/STAGING_BUDGET_LEDGER.json` and `outputs/ECONOMIC_CALIBRATION_REPORT.md`. No credential is included. '
    'The new user-authorized study supersedes the older cache/overhead blocking rule for measured gross savings at configured rates; '
    'native cache and actual-billing economics remain separate and UNVERIFIED. Earlier sections are historical; do not replay them.\n\n' + old[end:],
    encoding='utf-8')

path = root / 'ECONOMIC_PROOF_REPORT.md'
with path.open('a', encoding='utf-8') as file:
    file.write(f'\n## Independent verification\n\n{v["passed"]} final checks passed; 0 failed. '
        'All 214 external Windows tests passed, plus 33 new study tests in network-disabled Linux. '
        'Frozen source/release inventory and image identity are unchanged. See `run/final-verification.json`.\n')
print('DEDUP_REPORTS_AND_HANDOFF_UPDATED')
