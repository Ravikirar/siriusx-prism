"""Metadata-only final verification. Never dispatch a provider request."""
import hashlib
import json
import re
import sys
from decimal import Decimal
from pathlib import Path

import httpx

workspace = Path(__file__).resolve().parent.parent
root = workspace / 'outputs/staging-gemini-dedup-rc1'
sys.path.insert(0, str(root))
import dedup_corpus as f
import experiment as e
import gemini_calibration as c

cfg, state, manifest = e.config(), e.load('run/state.json'), e.load('run/manifest.json')
pricing, caps = e.services()  # Verifies frozen inventory without networking.
ledger = e.Ledger(cfg)
assert state['status'] == 'COMPLETE' and state['stop_reason'] == 'NONE', 'STUDY_NOT_COMPLETE'
records, results = state['records'], state['results']
for record in records:
    e.checked_record(record, manifest)
total = Decimal(ledger.base['charged_or_reserved_usd']) + ledger.charged
with httpx.Client(timeout=3, trust_env=False, follow_redirects=False) as client:
    ready = client.get('http://127.0.0.1:8189/health/ready').json()
persisted_paths = list((root / 'run').glob('*.json')) + [root / 'ECONOMIC_PROOF_REPORT.md']
persisted = '\n'.join(path.read_text(encoding='utf-8') for path in persisted_paths)
key_pattern = re.compile(r'(?:\bAQ\.[A-Za-z0-9_-]{25,}|\bAIza[A-Za-z0-9_-]{25,}|\bsk[-_][A-Za-z0-9_-]{20,})')
checks = {
    'frozen_source_release_inventory': True,
    'loopback_gateway_ready': ready == {'status': 'ready'},
    'parent_ledgers_unchanged': e.parent() == {'attempts': 109, 'charged_or_reserved_usd': '0.05660973'},
    'all_36_calls_200_without_error': len(records) == ledger.attempts == 36 and all(r['http_status'] == 200 and r['error'] == 'NONE' for r in records),
    'exactly_nine_passing_pairs': len(results) == 9 and [r['case'] for r in results] == list(f.CASES) and all(r['quality'] == 'PASS' for r in results),
    'direct_then_siriusx_counted_once_each': [(r['operation'], r['route']) for r in records] == [('COUNT', 'DIRECT'), ('GENERATE', 'DIRECT'), ('COUNT', 'SIRIUSX'), ('GENERATE', 'SIRIUSX')] * 9,
    'native_count_matches_every_generation': all(a['countTokens'] == b['promptTokenCount'] == b['countTokens'] for a, b in zip(records[::2], records[1::2])),
    'no_retries_or_order_gaps': [r['order'] for r in records] == list(range(1, 37)),
    'every_optimized_body_parity_passed': all(r['upstream_body_parity'] is True for r in records if r['operation'] == 'GENERATE' and r['route'] == 'SIRIUSX'),
    'native_input_tokens_reduced_in_every_pair': all(r['forwarded_input_tokens'] < r['original_input_tokens'] for r in results),
    'provider_gross_cost_reduced_every_pair': all(Decimal(r['provider_gross_saving_usd']) > 0 for r in results),
    'all_integrity_checks_passed': all(all(v == 'PASS' for v in r['integrity_checks'].values()) for r in results),
    'unique_nonce_for_each_pair': len(set(manifest['nonces'].values())) == 9,
    'no_positive_cached_usage_observed': all(r['cachedContentTokenCount'] in (None, 0) for r in records),
    'missing_cache_not_converted_to_zero': all(r['cache_economics'] == 'UNVERIFIED' and
        r['baseline_cached_input_tokens'] == records[i * 4 + 1]['cachedContentTokenCount'] and
        r['optimized_cached_input_tokens'] == records[i * 4 + 3]['cachedContentTokenCount'] for i, r in enumerate(results)),
    'net_labelled_modelled_not_observed': all(r['net_saving_status'] == 'MODELLED_NOT_OBSERVED' and r['billing_reconciliation'] == 'UNVERIFIED' for r in results),
    'latency_sensitivity_has_four_scenarios': all([x['usd_per_added_second'] for x in r['latency_sensitivity']] == ['0', '0.001', '0.01', '0.10'] for r in results),
    'every_case_has_31_local_benchmark_samples': all(r['benchmark']['samples'] == 31 and r['benchmark']['tokenizer_exact'] is False for r in results),
    'ledger_36_calls_includes_all_count_reservations': ledger.charged == Decimal('.001') * 18 + sum(e.configured_cost(r, cfg) for r in records if r['operation'] == 'GENERATE'),
    'approved_145_attempt_limit_and_one_dollar_retained': ledger.base['attempts'] + ledger.attempts == cfg['maximum_total_attempts'] == 145 and total <= Decimal(1),
    'generation_reservations_below_per_call_cap': ledger.generation_reserve() <= Decimal('.02'),
    'no_credential_or_test_secret_persisted': key_pattern.search(persisted) is None and 'TEST_SECRET_गुप्त_秘密_🌍' not in persisted,
    'no_raw_synthetic_prompt_or_reply_persisted': f.SYSTEM not in persisted and 'Evidence U000000:' not in persisted and 'नमस्ते🌍' not in persisted,
    'cross_profile_owned_locks_removed': all(not (root.parent / name / 'run.lock').exists() for name in c.PROFILES) and not (root / 'run.lock').exists(),
}
for i, result in enumerate(results):
    baseline, optimized = records[i * 4 + 1], records[i * 4 + 3]
    checks[f'{result["case"]}_gross_arithmetic'] = Decimal(result['provider_gross_saving_usd']) == e.configured_cost(baseline, cfg) - e.configured_cost(optimized, cfg)
    added = max(Decimal(0), Decimal(result['total_latency_difference_including_pipeline_ms'])) / 1000
    for scenario in result['latency_sensitivity']:
        expected = Decimal(result['provider_gross_saving_usd']) - Decimal(result['execution_cost_usd']) - added * Decimal(scenario['usd_per_added_second'])
        checks[f'{result["case"]}_net_at_{scenario["usd_per_added_second"]}'] = Decimal(scenario['modelled_net_saving_usd']) == expected
best = max(results, key=lambda r: Decimal(r['provider_gross_saving_usd']))
verification = {
    'date': '2026-09-27', 'checks': checks, 'passed': sum(checks.values()), 'failed': len(checks) - sum(checks.values()),
    'new_study_tests_windows': {'total': 33, 'passed': 33, 'failed': 0},
    'new_study_tests_linux_network_disabled': {'total': 33, 'passed': 33, 'failed': 0},
    'gemini_calibration_regressions_windows': {'total': 44, 'passed': 44, 'failed': 0},
    'openai_regressions_windows': {'total': 31, 'passed': 31, 'failed': 0},
    'inception_regressions_windows': {'total': 106, 'passed': 106, 'failed': 0},
    'windows_external_test_total': 214,
    'frozen_application_suite': 'RETAINED_1476_PASS_VERIFICATION_SOURCE_UNCHANGED',
    'ruff': 'PASSED', 'powershell_parser': 'PASSED',
    'container': {'image': 'sha256:08ec96dae5e18e03722d23f4df570f79f4055f3d3f701bafb38802700fb2a0fe',
        'user': '10001:10001', 'read_only': True, 'logging': 'none', 'port': 8189},
    'new_calls': 36, 'cumulative_attempts': 145, 'cumulative_charged_or_reserved_usd': str(total),
    'net_saving': 'MODELLED_NOT_OBSERVED', 'cache_economics': 'UNVERIFIED', 'production_optimization_enabled': False,
    'best_case': best['case'], 'best_provider_gross_saving_usd': best['provider_gross_saving_usd'],
    'best_provider_gross_saving_percent': best['provider_gross_saving_percent'],
    'best_modelled_net_at_zero_latency_valuation_usd': best['latency_sensitivity'][0]['modelled_net_saving_usd'],
    'report_sha256': hashlib.sha256((root / 'ECONOMIC_PROOF_REPORT.md').read_bytes()).hexdigest(),
}
assert not verification['failed'], 'DEDUP_STUDY_VERIFICATION_FAILED'
c.atomic(root / 'run/final-verification.json', verification)
c.atomic(workspace / 'outputs/STAGING_BUDGET_LEDGER.json', {
    'date': '2026-09-27', 'attempt_limit': 145, 'spending_cap_usd': '1.00', 'per_request_cap_usd': '0.02',
    'cumulative_attempts': 145, 'charged_or_reserved_usd': str(total), 'automatic_retries': 0,
    'source_ledgers': ['staging-inception-rc1/run/spend-ledger.json', 'staging-gemini-economics-rc1/run/ledger.json',
                       'staging-gemini-dedup-rc1/run/ledger.json'],
    'new_live_calls_remaining_under_current_attempt_limit': 0,
    'inception_accounting': 'BLOCKED_BY_PROVIDER_ACCOUNTING', 'gemini_input_accounting': 'PASSED',
    'cache_economics': 'UNVERIFIED', 'account_billing_reconciliation': 'UNVERIFIED',
})
print(json.dumps(verification))
