"""Closed Inception success metadata; raw content and fingerprints forbidden."""
import json
import os
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from uuid import UUID

from siriusx_beta2.errors import Code

FIELDS = frozenset({'version', 'request_id', 'client_id', 'timestamp_bucket', 'provider',
    'model', 'strategy', 'reason_code', 'cache_state', 'quality', 'original_tokens',
    'forwarded_tokens', 'output_tokens', 'provider_status', 'provider_cost_usd',
    'gross_saving_usd', 'execution_cost_usd', 'modelled_net_saving_usd',
    'optimization_ms', 'provider_ms', 'token_count_source'})


def record(request_id, client_id, *, reason_code, tokens, output_tokens, provider_ms):
    row = {'version': '0.1.0-beta.6', 'request_id': request_id, 'client_id': client_id,
        'timestamp_bucket': datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:00:00Z'),
        'provider': 'INCEPTION', 'model': 'mercury-2.5', 'strategy': 'NO_OP',
        'reason_code': reason_code, 'cache_state': 'UNKNOWN', 'quality': 'UNKNOWN',
        'original_tokens': tokens if tokens is not None else 0,
        'forwarded_tokens': tokens if tokens is not None else 0,
        'output_tokens': output_tokens if output_tokens is not None else 0,
        'provider_status': 200, 'provider_cost_usd': None,
        'gross_saving_usd': '0', 'execution_cost_usd': '0',
        'modelled_net_saving_usd': '0', 'optimization_ms': 0.0,
        'provider_ms': provider_ms,
        'token_count_source': 'PROVIDER_USAGE' if tokens is not None else 'UNAVAILABLE'}
    return validate(row)


def validate(value):
    try:
        if type(value) is not dict or set(value) != FIELDS:
            raise ValueError
        if (value['version'] != '0.1.0-beta.6' or value['provider'] != 'INCEPTION' or
                value['model'] != 'mercury-2.5' or value['strategy'] != 'NO_OP' or
                value['cache_state'] != 'UNKNOWN' or value['quality'] != 'UNKNOWN' or
                value['provider_status'] != 200 or value['provider_cost_usd'] is not None or
                value['token_count_source'] not in {'PROVIDER_USAGE', 'UNAVAILABLE'} or
                value['reason_code'] not in {Code.CACHE.value, Code.ROLLBACK.value}):
            raise ValueError
        for name in ('request_id', 'client_id'):
            if type(value[name]) is not str or str(UUID(value[name])) != value[name]:
                raise ValueError
        stamp = value['timestamp_bucket']
        if (type(stamp) is not str or datetime.strptime(stamp, '%Y-%m-%dT%H:00:00Z')
                .replace(tzinfo=timezone.utc).strftime('%Y-%m-%dT%H:00:00Z') != stamp):
            raise ValueError
        for name in ('original_tokens', 'forwarded_tokens', 'output_tokens'):
            if type(value[name]) is not int or not 0 <= value[name] <= 10000000:
                raise ValueError
        if (value['original_tokens'] != value['forwarded_tokens'] or
                (value['token_count_source'] == 'UNAVAILABLE' and value['original_tokens'] != 0)):
            raise ValueError
        for name in ('gross_saving_usd', 'execution_cost_usd', 'modelled_net_saving_usd'):
            if value[name] != '0' or not Decimal(value[name]).is_finite():
                raise ValueError
        for name in ('optimization_ms', 'provider_ms'):
            number = value[name]
            if type(number) not in (int, float) or not 0 <= number <= 60000:
                raise ValueError
        return value
    except Exception:  # noqa: BLE001 - fixed rejection never includes input
        raise ValueError('BETA6_TELEMETRY_REJECTED') from None


class Journal:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def write(self, value):
        line = json.dumps(validate(value), ensure_ascii=True, allow_nan=False) + '\n'
        if self.path.exists() and self.path.stat().st_size > 16 * 1024 * 1024:
            raise ValueError('BETA6_TELEMETRY_REJECTED')
        with self.path.open('a', encoding='utf-8') as handle:
            self.path.chmod(0o600)
            handle.write(line)
            handle.flush()
            os.fsync(handle.fileno())

    def records(self):
        if not self.path.exists():
            return []
        if self.path.stat().st_size > 17 * 1024 * 1024:
            raise ValueError('BETA6_TELEMETRY_REJECTED')
        with self.path.open(encoding='utf-8') as handle:
            return [validate(json.loads(line)) for line in handle]
