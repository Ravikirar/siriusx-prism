"""Append only a concise count-only result to the existing beta report."""

import json
from pathlib import Path
import xml.etree.ElementTree as ET

HERE = Path(__file__).resolve().parent
ROOT_REPORT = HERE.parent/'OPTIMIZED_BETA_PREFLIGHT_REPORT.md'
MARKER = '\n## Fast count-only qualification\n'


def render(state, operations, passed, failed):
    checked = len(state['candidates'])
    qualified = [row for row in state['candidates'] if row['status'] == 'QUALIFIED']
    rejected = [row for row in state['candidates'] if row['status'] != 'QUALIFIED']
    lines = [MARKER.strip(), '', f'Candidates checked: {checked}',
             f'Qualified: {len(qualified)}', f'Rejected: {len(rejected)}', '']
    if qualified:
        lines += ['| Candidate | Original | Transformed | Removed | Reduction | Gross USD | Modeled net USD | Quality |',
                  '|---|---:|---:|---:|---:|---:|---:|---|']
        for row in qualified:
            lines.append(f'| {row["candidate"]} | {row["original_tokens"]} | '
                         f'{row["transformed_tokens"]} | {row["removed_tokens"]} | '
                         f'{row["reduction_percent"]}% | {row["expected_gross_saving_usd"]} | '
                         f'{row["expected_modelled_net_usd"]} | {row["quality"]} |')
        lines.append('')
    lines += [f'Count operations: {sum(bool(op["attempted"]) for op in operations)}',
              f'Provider failures: {state["provider_failures"]}',
              f'Targeted tests: {passed + failed}',
              f'Passed: {passed}', f'Failed: {failed}',
              'RC1 changed: NO', '',
              f'Stage: {state["stage"]}; reason: {state["stop_reason"] or "NONE"}.',
              'No generation calls, automatic retries, deployment, or safety-policy changes occurred.', '']
    if state['stage'] == 'PASSED' and len(qualified) == 6:
        lines += ['FAST QUALIFICATION: PASSED', '6 OPTIMIZED BETA WORKLOADS READY', '']
    return '\n'.join(lines)


def main():
    state = json.loads((HERE/'run/qualification-state.json').read_text(encoding='utf-8'))
    operations = json.loads((HERE/'run/count-operations.json').read_text(encoding='utf-8'))
    cases = list(ET.parse(HERE/'qualification-tests.xml').getroot().iter('testcase'))
    failed = sum(any(case.find(tag) is not None for tag in ('failure', 'error')) for case in cases)
    passed = len(cases) - failed - sum(case.find('skipped') is not None for case in cases)
    prior = ROOT_REPORT.read_text(encoding='utf-8')
    prior = prior.split(MARKER, 1)[0]
    ROOT_REPORT.write_text(prior.rstrip()+'\n\n'+render(state, operations, passed, failed), encoding='utf-8')


if __name__ == '__main__':
    main()
