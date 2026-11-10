"""Run the release safety selectors in isolated offline test processes."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[2] / 'outputs'
GATE = ROOT / 'stage8-release/final-gate-20260929-final'
CASES = {
    'siriusx': (
        'tests/adversarial/test_privacy_routing.py::test_privacy_denial_preempts_content_bypass_and_optimizer_fault',
        'tests/adversarial/test_privacy_routing.py::test_forbidden_destination_is_stop_even_if_original_route_allowed',
        'tests/adversarial/test_plugin_gateway.py::test_blocked_privacy_during_saturation_never_forwards',
        'tests/adversarial/test_plugin_isolation.py::test_execution_types_are_explicit_and_unknown_sync_defaults_blocking',
        'tests/adversarial/test_legacy_callbacks.py::test_secrets_absent_from_logs_failures_command_line_and_files',
    ),
    'siriusx-beta2': (
        'tests/test_qualified_gateway.py',
        'tests/test_qualified_operations.py',
        'tests/test_cache_preflight.py::test_real_gemini_unknown_never_becomes_eligible',
    ),
    'siriusx-optimized-mini-tranche': (
        'tests/test_mini.py::test_no_ready_worker_uses_noop_not_forced_dedupe',
    ),
    'siriusx-beta2-integrity-remediation': (
        'tests/test_integrity_snapshot.py::test_request_mutation_never_uses_stale_snapshot',
    ),
    'siriusx-optimized-beta-preflight': (
        'tests/test_live_beta.py::test_six_receipts_bind_and_exact_worker_jobs',
        'tests/test_live_beta.py::test_binding_mismatch_skips_without_dispatch',
        'tests/test_qualification_run.py::test_provider_error_rejected_without_retry_and_breaker_stops_three',
        'tests/test_beta_tranche.py::test_spend_subcap_and_existing_caps_without_any_ledger_write',
        'tests/test_beta_tranche.py::test_three_consecutive_provider_errors_open_breaker',
        'tests/test_beta_tranche.py::test_exact_native_count_body_source_privacy_and_worker_gates',
    ),
}


def main() -> int:
    results = {}
    folder = GATE / 'safety'
    if folder.exists():
        raise ValueError('SAFETY_GATE_ALREADY_EXISTS')
    folder.mkdir()
    (folder / 'temp').mkdir()
    env = os.environ.copy()
    for name in tuple(env):
        if ('API_KEY' in name.upper() or 'ACCESS_TOKEN' in name.upper()
                or 'AUTHORIZATION' in name.upper()):
            env.pop(name, None)
    for project, selectors in CASES.items():
        env['PYTHONPATH'] = os.pathsep.join((str(ROOT / project),
            str(ROOT / 'siriusx'), str(ROOT / 'siriusx-beta2'),
            str(ROOT / 'siriusx-beta2-dedupe-investigation'),
            str(ROOT.parent / 'work/beta2-crypto-deps')))
        report = folder / f'{project}.xml'
        command = [sys.executable, '-m', 'pytest', '-q', '-p', 'no:cacheprovider',
            '--basetemp', str(folder / 'temp' / project),
            '--junitxml', str(report), *selectors]
        completed = subprocess.run(command, cwd=ROOT / project, env=env,
            capture_output=True, text=True, timeout=180, check=False)
        (folder / f'{project}.log').write_text(
            completed.stdout + completed.stderr, encoding='utf-8')
        if report.exists():
            root = ElementTree.parse(report).getroot()
            suites = list(root.iter('testsuite'))
            data = suites[0].attrib
            total = int(data['tests'])
            failed = int(data['failures']) + int(data['errors'])
            skipped = int(data['skipped'])
        else:
            total, failed, skipped = 0, 1, 0
        results[project] = {'passed': total - failed - skipped,
                            'failed': failed, 'skipped': skipped,
                            'exit_code': completed.returncode}
        print(json.dumps({'project': project, **results[project]}), flush=True)
    totals = {key: sum(result[key] for result in results.values())
              for key in ('passed', 'failed', 'skipped')}
    (folder / 'SAFETY_GATE.json').write_text(json.dumps(
        {'projects': results, 'totals': totals}, indent=2, sort_keys=True) + '\n',
        encoding='utf-8')
    print(json.dumps({'TOTAL': totals}), flush=True)
    return 0 if totals['failed'] == 0 and all(row['exit_code'] == 0
                                               for row in results.values()) else 1


if __name__ == '__main__':
    raise SystemExit(main())
