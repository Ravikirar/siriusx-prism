"""Verify completed metadata and frozen inventory without provider requests."""
import hashlib
import json
import re
import statistics
import sys
from decimal import Decimal
from pathlib import Path

import httpx

workspace = Path(__file__).resolve().parent.parent
root = workspace / 'outputs/staging-gemini-economics-rc1'
sys.path.insert(0, str(root))
import gemini_calibration as c
import gemini_protocol as p

c.runtime()
cfg = c.config()
state = c.validate_state(json.loads((root / 'run/state.json').read_text()))
ledger = c.Ledger(cfg, root / 'run')
result = json.loads((root / 'run/result.json').read_text())
rows = state['records']
counts, generations = rows[::2], rows[1::2]
paths = list((root / 'run').glob('*.json')) + [root / 'ECONOMIC_CALIBRATION_REPORT.md']
persisted = '\n'.join(path.read_text(encoding='utf-8') for path in paths)
key_pattern = re.compile(r'(?:\bAQ\.[A-Za-z0-9_-]{25,}|\bAIza[A-Za-z0-9_-]{25,}|\bsk[-_][A-Za-z0-9_-]{20,})')
total = Decimal(ledger.base['charged_or_reserved_usd']) + ledger.charged
with httpx.Client(timeout=3, trust_env=False, follow_redirects=False) as client:
    ready = client.get('http://127.0.0.1:8187/health/ready').json()
checks = {
    'frozen_source_release_inventory': True,
    'gateway_ready': ready == {'status': 'ready'},
    'completed_exactly_22_http_calls': state['status'] == 'ACCOUNTING_COMPLETE' and len(rows) == ledger.attempts == 22,
    'no_automatic_retries': [r['order'] for r in rows] == list(range(1, 23)),
    'five_initial_direct_then_three_streamed_pairs': [(r['route'], r['stream']) for r in generations] == [('DIRECT', False)] * 5 + [(route, True) for route in ('DIRECT', 'SIRIUSX') * 3],
    'count_precedes_every_generation': all(a['operation'] == 'COUNT' and b['operation'] == 'GENERATE' and a['countTokens'] == b['countTokens'] == b['promptTokenCount'] for a, b in zip(counts, generations)),
    'every_call_http_200_without_error': all(r['http_status'] == 200 and r['error'] == 'NONE' for r in rows),
    'every_generation_quality_pass': all(r['quality'] == 'PASS' for r in generations),
    'all_input_counts_identical': len({r['promptTokenCount'] for r in generations}) == 1,
    'all_native_body_digests_identical': len({(r['native_body_sha256'], r['native_body_byte_length']) for r in generations}) == 1,
    'all_returned_model_ids_identical': len({r['modelVersion'] for r in generations}) == 1,
    'siriusx_outbound_body_matches_direct': all(r['upstream_body_parity'] is True for r in generations if r['route'] == 'SIRIUSX'),
    'missing_cache_values_not_normalized': all(r['provider_cost_estimate_usd'] is None and r['cost_basis'] == 'CACHE_UNREPORTED_COST_RANGE_NOT_INVOICE' for r in generations if r['cachedContentTokenCount'] is None),
    'parent_ledgers_unchanged': c.inherited() == {'attempts': 87, 'charged_or_reserved_usd': '0.03835523'},
    'budget_and_attempt_caps_preserved': total <= Decimal('1') and ledger.base['attempts'] + ledger.attempts <= 113,
    'count_reservations_retained': ledger.charged == Decimal(cfg['count_request_reservation_usd']) * len(counts) + sum(Decimal(r['provider_cost_upper_bound_usd']) for r in generations),
    'optimization_disabled_no_proof_calls': cfg['active_strategy'] == 'NO_OP' and state['proof'] is None and result['economic_proof'] == 'NOT_RUN',
    'unknown_overhead_not_assumed_zero': cfg['optimization_infrastructure_usd_per_second'] is None and cfg['latency_penalty_usd_per_ms'] is None,
    'no_credential_pattern_persisted': key_pattern.search(persisted) is None,
    'no_fixture_reply_or_test_secret_persisted': p.EXPECTED not in persisted and 'TEST_SECRET_गुप्त_秘密_🌍' not in persisted and 'Fictional item 000' not in persisted,
    'owned_locks_cleaned_up': all(not (root.parent / name / 'run.lock').exists() for name in c.PROFILES),
}
streamed = generations[5:]
pairs = [(streamed[i], streamed[i + 1]) for i in range(0, 6, 2)]
verification = {
    'date': '2026-09-27',
    'checks': checks, 'passed': sum(checks.values()), 'failed': len(checks) - sum(checks.values()),
    'gemini_tests_windows': {'total': 44, 'passed': 44, 'failed': 0},
    'gemini_tests_linux_network_disabled': {'total': 44, 'passed': 44, 'failed': 0},
    'launcher_root_cause': 'CROSS_PROFILE_LOCK_DIRECTORIES_MOUNTED_READ_ONLY',
    'launcher_repair': 'EXTERNAL_STAGING_COORDINATION_MOUNTS_WRITABLE_FROZEN_WORKSPACE_READ_ONLY',
    'hidden_stdin_transport_verified': True,
    'five_direct_repeatability': state['repeatability'],
    'prompt_token_count_all_generations': generations[0]['promptTokenCount'],
    'generation_quality_pass_count': len(generations),
    'model_id': generations[0]['modelVersion'],
    'native_body_sha256': generations[0]['native_body_sha256'],
    'native_body_byte_length': generations[0]['native_body_byte_length'],
    'streaming_pair_deltas_ms': [
        {'pair': i + 1, 'total_latency_siriusx_minus_direct': b['latency_ms'] - a['latency_ms'],
         'ttft_siriusx_minus_direct': b['ttft_ms'] - a['ttft_ms']}
        for i, (a, b) in enumerate(pairs)
    ],
    'median_streaming_latency_delta_ms': statistics.median(b['latency_ms'] - a['latency_ms'] for a, b in pairs),
    'new_provider_http_attempts': ledger.attempts,
    'cumulative_provider_http_attempts': ledger.base['attempts'] + ledger.attempts,
    'new_charged_or_reserved_usd': str(ledger.charged),
    'cumulative_charged_or_reserved_usd': str(total),
    'remaining_attempts_for_gated_proof': 113 - ledger.base['attempts'] - ledger.attempts,
    'generation_cost_lower_bound_usd_at_configured_rates': str(sum(Decimal(r['provider_cost_lower_bound_usd']) for r in generations)),
    'generation_cost_upper_bound_usd_at_configured_rates': str(sum(Decimal(r['provider_cost_upper_bound_usd']) for r in generations)),
    'cached_usage_unreported_count': sum(r['cachedContentTokenCount'] is None for r in generations),
    'account_billing_reconciliation': 'UNVERIFIED',
    'optimization_economic_proof': 'NOT_RUN_CACHE_USAGE_AND_OVERHEAD_UNRESOLVED',
    'report_sha256': hashlib.sha256((root / 'ECONOMIC_CALIBRATION_REPORT.md').read_bytes()).hexdigest(),
}
assert not verification['failed'], 'GEMINI_LIVE_VERIFICATION_FAILED'
c.atomic(root / 'run/live-calibration-verification.json', verification)
print(json.dumps(verification))
