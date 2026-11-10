"""Closed Beta.3 metadata journal. No prompt-derived text or hashes."""
import json
import os
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from uuid import UUID

from siriusx_beta2.errors import Code

FIELDS = frozenset({'version', 'request_id', 'client_id', 'timestamp_bucket', 'provider', 'model',
    'strategy', 'reason_code', 'cache_state', 'quality', 'original_tokens', 'forwarded_tokens',
    'output_tokens', 'provider_status', 'provider_cost_usd', 'gross_saving_usd',
    'execution_cost_usd', 'modelled_net_saving_usd', 'optimization_ms', 'provider_ms'})


def make(request_id, client_id, *, strategy, reason_code, cache_state, quality,
         original_tokens, forwarded_tokens, output_tokens, provider_status,
         provider_cost_usd, gross_saving_usd, execution_cost_usd,
         modelled_net_saving_usd, optimization_ms, provider_ms):
    value = {'version': '0.1.0-beta.3', 'request_id': request_id, 'client_id': client_id,
        'timestamp_bucket': datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:00:00Z'),
        'provider': 'GEMINI', 'model': 'gemini-3.8-flash', 'strategy': strategy,
        'reason_code': reason_code, 'cache_state': cache_state, 'quality': quality,
        'original_tokens': original_tokens, 'forwarded_tokens': forwarded_tokens,
        'output_tokens': output_tokens, 'provider_status': provider_status,
        'provider_cost_usd': provider_cost_usd, 'gross_saving_usd': gross_saving_usd,
        'execution_cost_usd': execution_cost_usd, 'modelled_net_saving_usd': modelled_net_saving_usd,
        'optimization_ms': optimization_ms, 'provider_ms': provider_ms}
    return validate(value)


def validate(value):
    try:
        if type(value) is not dict or set(value) != FIELDS:
            raise ValueError
        if value['version'] != '0.1.0-beta.3' or value['provider'] != 'GEMINI' or value['model'] != 'gemini-3.8-flash':
            raise ValueError
        for name in ('request_id', 'client_id'):
            if type(value[name]) is not str or str(UUID(value[name])) != value[name]:
                raise ValueError
        stamp = value['timestamp_bucket']
        if type(stamp) is not str or datetime.strptime(stamp, '%Y-%m-%dT%H:00:00Z').replace(tzinfo=timezone.utc).strftime('%Y-%m-%dT%H:00:00Z') != stamp:
            raise ValueError
        if value['strategy'] not in {'NO_OP', 'DEDUPLICATE'} or value['reason_code'] not in {c.value for c in Code}:
            raise ValueError
        if value['cache_state'] not in {'UNKNOWN', 'CACHE_INELIGIBLE'} or value['quality'] not in {'PASS', 'UNKNOWN'}:
            raise ValueError
        for name in ('original_tokens', 'forwarded_tokens', 'output_tokens'):
            if type(value[name]) is not int or not 0 <= value[name] <= 10000000:
                raise ValueError
        if not 0 < value['forwarded_tokens'] <= value['original_tokens'] or value['provider_status'] != 200:
            raise ValueError
        for name in ('provider_cost_usd', 'gross_saving_usd', 'execution_cost_usd', 'modelled_net_saving_usd'):
            amount = value[name]
            if type(amount) is not str or len(amount) > 80 or not Decimal(amount).is_finite() or abs(Decimal(amount)) > 100:
                raise ValueError
        for name in ('optimization_ms', 'provider_ms'):
            number = value[name]
            if type(number) not in (int, float) or not 0 <= number <= 60000:
                raise ValueError
        return value
    except Exception:  # noqa: BLE001 - never reflect a sensitive value
        raise ValueError('BETA3_TELEMETRY_REJECTED') from None


class Journal:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def write(self, value):
        line = json.dumps(validate(value), ensure_ascii=True, allow_nan=False) + '\n'
        if self.path.exists() and self.path.stat().st_size > 16 * 1024 * 1024:
            raise ValueError('BETA3_TELEMETRY_REJECTED')
        with self.path.open('a', encoding='utf-8') as handle:
            self.path.chmod(0o600)
            handle.write(line)
            handle.flush()
            os.fsync(handle.fileno())

    def records(self):
        if not self.path.exists():
            return []
        if self.path.stat().st_size > 17 * 1024 * 1024:
            raise ValueError('BETA3_TELEMETRY_REJECTED')
        with self.path.open(encoding='utf-8') as handle:
            return [validate(json.loads(line)) for line in handle]
