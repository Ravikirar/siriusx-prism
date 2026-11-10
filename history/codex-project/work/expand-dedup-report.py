"""Expose every case's resource and latency sensitivity metadata."""
import json
from decimal import Decimal
from pathlib import Path

root = Path(__file__).resolve().parent.parent / 'outputs/staging-gemini-dedup-rc1'
state = json.loads((root / 'run/state.json').read_text())
assert state['status'] == 'COMPLETE' and len(state['results']) == 9
lines = ['\n## Resource measurements for every case\n',
    '| Case | Transform wall ms | Transform CPU ms | Wall median / P95 ms | CPU median / P95 ms | Peak Python allocation bytes | Units inspected | Bytes processed |',
    '|---|---:|---:|---|---|---:|---:|---:|']
for r in state['results']:
    b = r['benchmark']
    lines.append(f'| {r["case"]} | {r["transform_wall_ms"]:.3f} | {r["transform_cpu_ms"]:.3f} | '
        f'{b["wall_median_ms"]:.3f} / {b["wall_p95_ms"]:.3f} | {b["cpu_median_ms"]:.3f} / {b["cpu_p95_ms"]:.3f} | '
        f'{b["peak_incremental_python_allocations_bytes"]} | {b["context_units_inspected"]} | {b["bytes_processed"]} |')
lines += ['', '## Completion-latency sensitivity for every case', '',
    'Modelled net USD at each stated valuation. Negative values remain negative; they would not qualify under that customer valuation. '
    'Observed differences are sequential-pair measurements, not causal estimates of optimizer latency.', '',
    '| Case | Added completion ms, signed | Net at $0/s | Net at $0.001/s | Net at $0.01/s | Net at $0.10/s | Break-even USD per added completion second |',
    '|---|---:|---:|---:|---:|---:|---|']
for r in state['results']:
    lines.append('| ' + r['case'] + ' | ' + r['total_latency_difference_including_pipeline_ms'] + ' | ' +
        ' | '.join(x['modelled_net_saving_usd'] for x in r['latency_sensitivity']) + ' | ' +
        (r['break_even_latency_usd_per_added_second'] or 'No positive completion delay in this pair') + ' |')
lines += ['', '## Alternative: first-token latency valuation', '',
    'For streaming customers who value first-visible-token delay, apply the same policy scenarios to TTFT instead of completion time. '
    'These are alternative penalty dimensions; do not charge both by default. '
    'The best gross-saving pair had a +276.601 ms TTFT change despite a -89.198 ms completion change. '
    'Consequently a positive completion-based result does not prove a positive result for every first-token valuation.', '',
    '| Case | TTFT change ms, signed | Net at $0/s | Net at $0.001/s | Net at $0.01/s | Net at $0.10/s | Break-even USD per added TTFT second |',
    '|---|---:|---:|---:|---:|---:|---|']
alternative = []
for r in state['results']:
    available = Decimal(r['provider_gross_saving_usd']) - Decimal(r['execution_cost_usd'])
    added = max(Decimal(0), Decimal(r['ttft_difference_including_pipeline_ms'])) / 1000
    values = [available - added * Decimal(x) for x in ('0', '0.001', '0.01', '0.10')]
    threshold = str(available / added) if added else None
    alternative.append({'case': r['case'], 'latency_dimension': 'TTFT_ALTERNATIVE_NOT_ADDITIONAL_PENALTY',
        'added_ttft_seconds': str(added), 'break_even_usd_per_added_second': threshold,
        'modelled_net_saving_usd': [str(x) for x in values]})
    lines.append('| ' + r['case'] + ' | ' + r['ttft_difference_including_pipeline_ms'] + ' | ' +
        ' | '.join(str(x) for x in values) + ' | ' + (threshold or 'No positive TTFT delay in this pair') + ' |')
with (root / 'ECONOMIC_PROOF_REPORT.md').open('a', encoding='utf-8') as file:
    file.write('\n'.join(lines) + '\n')
(root / 'run/ttft-sensitivity.json').write_text(json.dumps(alternative, indent=2), encoding='utf-8')
print('ALL_CASE_RESOURCE_AND_COMPLETION_TTFT_SENSITIVITY_REPORTED')
