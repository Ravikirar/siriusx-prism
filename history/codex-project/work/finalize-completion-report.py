"""Consolidate existing metadata; no credentials, raw content or provider calls."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'outputs/staging-inception-rc1'))
import checkpoint_investigation as ci
import g_stream_investigation as g
import staging as s

root = s.ROOT / 'run/completion-verified'
checkpoint, state = g.load(root)
result = ci.read_json(root / 'conclusions.json')
assert state['status'] == 'COMPLETE' and result['functional_staging_gate'] == 'PASSED'
records = state['observations']
assert len(records) == 10 and all(r['quality'] == 'PASS' and r['error'] == 'NONE' for r in records)
s.verify_release()
old = ci.read_json(s.ROOT / 'run/checkpoint-investigation/conclusions.json')
variance = {'retained_identical_B': old['expanded_identical_B_variance'],
            'identical_G_stream': ci.read_json(root / 'G-accounting-variance.json'),
            'repeated_cache_payloads_separate_routes': ci.variance(
                [r['prompt_tokens'] for r in records if r['case'] == 'K'],
                [r['prompt_tokens'] for r in records if r['case'] == 'L'])}
variance['repeated_cache_payloads_separate_routes']['limitation'] = (
    'K and L have different route-labelled prefixes. Their ranges cannot prove cross-route accounting parity. '
    'Each route repeats an identical payload; usage is never normalized.')
ci.atomic_json(root / 'accounting-repeatability.json', variance)
for route in ('DIRECT', 'SIRIUSX'):
    group = [r for r in records if r['case'] in {'K', 'L'} and r['route'] == route]
    assert len({r['client_probe']['outbound_request']['sha256'] for r in group}) == 1
for r in records:
    if r['server_probe']:
        assert r['server_probe']['outbound_request'] == r['client_probe']['outbound_request']
        assert r['server_probe']['framing']['synthetic_output_check'] == 'PASS'
        assert r['server_probe']['framing']['total_bytes'] == r['client_probe']['framing']['total_bytes']
report_path = s.ROOT / 'STAGING_REPORT_RC1.md'
report = report_path.read_text(encoding='utf-8')
report = report.replace('FUNCTIONAL STAGING GATE: PASSED', 'FUNCTIONAL STAGING: PASSED')
report = report.replace('87/100 cumulative; 10 new', '87/100 cumulative; 9 newly dispatched, 1 retained successful DIRECT observation')
report = report.replace('run/g-stream-investigation/state.json', 'run/completion-verified/state.json')
report = report.replace('run/g-stream-investigation/G-accounting-variance.json', 'run/completion-verified/G-accounting-variance.json')
report = report.replace('run/g-stream-investigation/previous-report.md', 'run/completion-verified/previous-report.md')
report = report.replace('Cache hits demonstrate provider-reported reuse', 'The last SiriusX cache trial reported 759 cached input tokens. Cache hits demonstrate provider-reported reuse')
overview = '''## Final outcome — 2026-09-27

| Required conclusion | Result |
|---|---|
| Functional parity | PASSED: prior nonstream/tool/JSON/code cases, prior A/E/F stream pairs, two G Unicode stream pairs, six cache requests |
| Provider latency | All ten final observations completed in 0.739–1.878 seconds. Historical DIRECT F timeout is a provider diagnostic event; historical G timeout cause remains UNKNOWN |
| Direct accounting repeatability | UNRELIABLE: identical B input counts span 2265–2355; identical K counts span 2305–2383 |
| SiriusX accounting repeatability | UNRELIABLE: identical B counts span 2272–2331; identical L counts span 2317–2370 |
| Request-body parity | PASSED: G identical across both routes; each cache route repeated identical bytes and prefixes; every SiriusX upstream body matched its prepared client body |
| Quality checks | Final ten observations PASS. Earlier QUALITY_FAIL remains in the historical receipts and fully reserved; cause UNKNOWN because its raw reply was discarded |
| Streaming | PASSED in final samples: DONE, valid SSE/UTF-8, complete usage, identical upstream/client byte totals, upstream synthetic quality witness PASS |
| Budget used | $0.03835523 estimated/charged/reserved; 87/100 attempts; $1 cap unchanged |
| Economic calibration status | BLOCKED BY PROVIDER ACCOUNTING; UNVERIFIED |

The final continuation dispatched nine calls with **zero retries**. It retained the already successful DIRECT G call rather than repeating it. Old stopped checkpoints, failures and reservations remain intact. No calls remain scheduled. The normal gateway has been restored; the temporary observer has been stopped.

The short G prompt reported 16 input tokens consistently in this sample. That does not resolve repeatability failures on larger identical B/K/L requests. The provider-reported cache hit is an observation, not proof of invoice or promotional-credit accounting. Optimization stays disabled; no economic saving or production readiness is claimed.

'''
report = report.replace('## Stream path and interpretation', overview + '## Stream path and interpretation', 1)
report += '\n## Accounting repeatability statistics\n\n'
report += '| Payload | Route | Samples | Min | Max | Median | Absolute spread | Spread / minimum % |\n|---|---|---|---|---|---|---|---|\n'
for label, key in [('B (retained)', 'retained_identical_B'), ('G (stream)', 'identical_G_stream'), ('K/L (separate prefixes)', 'repeated_cache_payloads_separate_routes')]:
    for route in ('direct', 'siriusx'):
        v = variance[key][route]
        values = [label, route.upper(), v['samples'], v['minimum'], v['maximum'], v['median'], v['absolute_spread'], v['percentage_spread_of_minimum']]
        report += '| ' + ' | '.join(map(str, values)) + ' |\n'
report += ('\nAll four retained SiriusX B observations fall within the expanded five-sample DIRECT B range. '
    'Both SiriusX G observations equal the DIRECT G count. Observed ranges are samples, not confidence intervals; '
    'K/L have different prefixes and must not be interpreted as matched direct/proxy input-count parity. '
    '[Complete statistics](run/completion-verified/accounting-repeatability.json).\n')
report_path.write_text(report, encoding='utf-8')
readme = s.ROOT / 'README.md'
text = readme.read_text(encoding='utf-8')
start, end = text.index('## Final investigation status'), text.index('## Launcher history')
text = text[:start] + '''## Final investigation status

**FUNCTIONAL STAGING: PASSED. ECONOMIC CALIBRATION: BLOCKED BY PROVIDER ACCOUNTING.** The two Unicode streaming pairs and all six cache trials completed successfully. The final continuation sent nine calls without retries and retained one earlier successful DIRECT observation. The cumulative ledger is **87 attempts and $0.03835523 estimated/reserved**. All **106 external staging tests pass on Windows and Linux**. The original gateway is restored, its timeout remains 30 seconds, and frozen RC1 is unchanged. Optimization stays disabled. The metadata dashboard shows functional and economic status separately. See [STAGING_REPORT_RC1.md](STAGING_REPORT_RC1.md) and [completion checkpoint](run/completion-verified/state.json). No further calls are scheduled; completed and stopped journals are never replayed.

''' + text[end:]
readme.write_text(text, encoding='utf-8')
print(json.dumps({'report_updated': True, 'functional_staging': 'PASSED', 'economic_accounting': 'UNVERIFIED', 'real_requests': 0}))
