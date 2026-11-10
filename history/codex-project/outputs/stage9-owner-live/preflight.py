"""Read-only Stage 9 checks against the installed owner-local artifact."""
from __future__ import annotations

import json
import os
import re
from dataclasses import asdict
from hashlib import sha256
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'outputs'
HERE = Path(__file__).resolve().parent
STATE = OUT / 'siriusx-beta/run'
FORBIDDEN = {'prompt', 'messages', 'content', 'authorization', 'api_key',
             'secret', 'embedding', 'output', 'response_body'}
KEY_PATTERN = re.compile(r'(?:AQ\.[A-Za-z0-9_-]{30,}|AIza[0-9A-Za-z_-]{30,}|'
                         r'sk[_-][0-9A-Za-z_-]{30,})')


def safe_metadata(value: object) -> bool:
    if isinstance(value, dict):
        return all(not any(term in str(key).lower() for term in FORBIDDEN)
                   and safe_metadata(item) for key, item in value.items())
    if isinstance(value, list):
        return all(safe_metadata(item) for item in value)
    return not (isinstance(value, str) and KEY_PATTERN.search(value))


def main() -> None:
    import siriusx_beta2
    import siriusx_optimizer
    from siriusx_beta2.config import BetaConfig
    from siriusx_beta2.controls import Controls, ParentLedgerGuard
    from siriusx_beta2.qualified_service import GenerationCircuitBreaker
    from siriusx_beta2_stage7 import prism_gemini38_profile as profile

    installed = (HERE / 'installed').resolve()
    assert Path(siriusx_beta2.__file__).resolve().is_relative_to(installed)
    assert Path(siriusx_optimizer.__file__).resolve().is_relative_to(installed)
    identity = json.loads((OUT / 'releases/v0.1.0-beta.2/revision-5/'
                           'RELEASE_IDENTITY.json').read_text(encoding='utf-8'))
    wheel = OUT / 'releases/v0.1.0-beta.2/revision-5/dist/'
    wheel = next(wheel.glob('*.whl'))
    assert sha256(wheel.read_bytes()).hexdigest() == identity['wheel_sha256']
    config = BetaConfig.load(STATE / 'beta_config.json')
    assert asdict(config) == asdict(BetaConfig())
    flags = Controls(STATE / 'controls.json').read()
    assert flags['privacy_allowed'] and flags['route_allowed']
    assert config.maximum_total_provider_spend_usd == '1.00'
    assert config.maximum_request_cost_usd == '0.02'
    os.environ['SIRIUSX_PARENT_LEDGER_PATH'] = str(
        (OUT / 'STAGING_BUDGET_LEDGER.json').resolve())
    ParentLedgerGuard().check()
    assert profile.MODEL == 'gemini-3.8-flash'
    assert profile.BASE.startswith('https://generativelanguage.googleapis.com/')
    assert not GenerationCircuitBreaker().open
    assert (installed / 'siriusx_beta2/beta_dashboard/index.html').is_file()

    auth = json.loads((STATE / 'auth-verifiers.json').read_text(encoding='utf-8'))
    allowed = set().union(*(set(row['cases']) for row in auth.values()))
    qualified = {f'SYN-{i:02d}' for i in (2, 3, 5, 6, 8, 9)}
    journal_rows = 0
    for name in ('metadata.jsonl', 'metadata-beta2.jsonl'):
        path = STATE / name
        if path.exists():
            for line in path.read_text(encoding='utf-8').splitlines():
                if line:
                    assert safe_metadata(json.loads(line))
                    journal_rows += 1
    result = {
        'artifact_hash_verified': True,
        'provider_model_profile': profile.MODEL,
        'provider_credential_verified': False,
        'dashboard_packaged': True,
        'parent_ledger_pin_verified': True,
        'spend_cap_usd': config.maximum_total_provider_spend_usd,
        'per_request_cap_usd': config.maximum_request_cost_usd,
        'privacy_allowed': flags['privacy_allowed'],
        'route_allowed': flags['route_allowed'],
        'shutdown': flags['shutdown'],
        'live_approved': flags['live_approved'],
        'optimization_enabled': flags['optimization_enabled'],
        'circuit_breaker_present': True,
        'qualified_route_client_enrolled': bool(allowed & qualified),
        'general_owner_prompt_supported': False,
        'telemetry_rows_checked': journal_rows,
        'telemetry_sensitive_field_scan': 'PASS',
        'provider_calls': 0,
        'gateway_started': False,
    }
    (HERE / 'PREFLIGHT_METADATA.json').write_text(
        json.dumps(result, indent=2, sort_keys=True) + '\n', encoding='utf-8')
    print('STAGE9_READ_ONLY_PREFLIGHT PASS')


if __name__ == '__main__':
    main()
