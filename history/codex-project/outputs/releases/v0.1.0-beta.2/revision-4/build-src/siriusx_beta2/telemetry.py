"""Closed metadata journal; values and keys cannot carry arbitrary content."""
import json
import math
import os
import threading
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from uuid import UUID

from .cache_applicability import (
    CacheApplicability,
    CacheReason,
    CacheState,
    EvidenceSource,
)
from .errors import Code
from .protocol import MODEL


@dataclass(frozen=True)
class BetaRecord:
    request_id: str
    client_id: str
    timestamp_bucket: str
    provider: str = 'GEMINI'
    model: str = MODEL
    strategy: str = 'NO_OP'
    reason_code: str = Code.ROLLBACK.value
    status: str = 'SENT'
    input_tokens_before: int | None = None
    input_tokens_after: int | None = None
    duplicate_tokens_removed: int = 0
    duplicate_ratio: str | None = None
    provider_cost_before: str | None = None
    provider_cost_after: str | None = None
    provider_gross_saving: str | None = None
    execution_cost: str | None = None
    diagnostic_count_reservations: str = '0'
    modelled_net_saving: str | None = None
    modelled_net_saving_zero_latency: str | None = None
    modelled_saving_percent: str | None = None
    candidate_net_saving: str | None = None
    transform_latency_ms: float | None = None
    added_latency_ms: float | None = None
    provider_ttft_ms: float | None = None
    provider_ttft_delta_ms: float | None = None
    total_latency_ms: float | None = None
    quality_status: str = 'UNKNOWN'
    fallback_action: str = 'NONE'
    error_category: str = 'NONE'
    cached_input_tokens: int | None = None
    completion_tokens: int | None = None
    reasoning_tokens: int | None = None
    total_tokens: int | None = None
    cost_basis: str = 'CACHE_CONSERVATIVE_MODEL_NOT_INVOICE'
    optimizer_version: str = '0.1.0-beta.2'
    cache_state: str = 'UNKNOWN'
    cache_reason_code: str = 'CACHE_STATUS_UNKNOWN'
    cache_evidence_source: str = 'UNVERIFIED'
    cache_confidence: float = 0.0


FIELDS = set(BetaRecord.__dataclass_fields__)
MONEY = {'provider_cost_before', 'provider_cost_after', 'provider_gross_saving', 'execution_cost',
         'diagnostic_count_reservations', 'modelled_net_saving', 'modelled_net_saving_zero_latency',
         'modelled_saving_percent', 'candidate_net_saving', 'duplicate_ratio'}
COUNTS = {'input_tokens_before', 'input_tokens_after', 'duplicate_tokens_removed', 'cached_input_tokens',
          'completion_tokens', 'reasoning_tokens', 'total_tokens'}
TIMES = {'transform_latency_ms', 'added_latency_ms', 'provider_ttft_ms', 'provider_ttft_delta_ms', 'total_latency_ms'}


def validate(value):
    try:
        if type(value) is not dict or set(value) != FIELDS:
            raise ValueError
        for name in ('request_id', 'client_id'):
            if type(value[name]) is not str or str(UUID(value[name])) != value[name]:
                raise ValueError
        timestamp = datetime.strptime(value['timestamp_bucket'], '%Y-%m-%dT%H:00:00Z').replace(tzinfo=timezone.utc)
        if timestamp.strftime('%Y-%m-%dT%H:00:00Z') != value['timestamp_bucket']:
            raise ValueError
        fixed = {'provider': {'GEMINI'}, 'model': {MODEL, 'gemini-3.8-flash'}, 'strategy': {'NO_OP', 'DEDUPLICATE', 'STOP'},
                 'reason_code': {c.value for c in Code}, 'status': {'SENT', 'BLOCKED', 'FAILED'},
                 'quality_status': {'PASS', 'WARN', 'FAIL', 'UNKNOWN'}, 'fallback_action': {'NONE', 'RAW_FORWARD', 'STOP'},
                 'error_category': {'NONE', *[c.value for c in Code]},
                 'cost_basis': {'CACHE_CONSERVATIVE_MODEL_NOT_INVOICE'}, 'optimizer_version': {'0.1.0-beta.2'}}
        for name, allowed in fixed.items():
            if type(value[name]) is not str or value[name] not in allowed:
                raise ValueError
        if any(type(value[name]) is not str for name in ('cache_state','cache_reason_code','cache_evidence_source')):
            raise ValueError
        CacheApplicability(CacheState(value['cache_state']),CacheReason(value['cache_reason_code']),
            EvidenceSource(value['cache_evidence_source']),value['cache_confidence'])
        for name in MONEY:
            amount = value[name]
            if amount is not None and (type(amount) is not str or len(amount) > 80
                    or not Decimal(amount).is_finite() or abs(Decimal(amount)) > 1000000):
                raise ValueError
        for name in COUNTS:
            count = value[name]
            if count is not None and (type(count) is not int or not 0 <= count <= 10000000):
                raise ValueError
        for name in TIMES:
            duration = value[name]
            if duration is not None and (type(duration) not in (int, float) or not math.isfinite(duration) or abs(duration) > 3600000):
                raise ValueError
        if value['duplicate_ratio'] is not None and not 0 <= Decimal(value['duplicate_ratio']) <= 1:
            raise ValueError
        if value['status'] == 'SENT':
            before, after = value['input_tokens_before'], value['input_tokens_after']
            if before is None or after is None or not 0 < after <= before:
                raise ValueError
            if value['duplicate_tokens_removed'] != before - after:
                raise ValueError
            if value['strategy'] == 'DEDUPLICATE' and (value['quality_status'] != 'PASS'
                    or value['fallback_action'] != 'NONE' or value['modelled_net_saving'] is None
                    or Decimal(value['modelled_net_saving']) <= 0):
                raise ValueError
            if value['strategy'] == 'NO_OP' and before != after:
                raise ValueError
        elif value['strategy'] != 'STOP' or value['fallback_action'] != 'STOP':
            raise ValueError
        return value
    except Exception:  # noqa: BLE001 - suppress content-bearing failure details
        raise ValueError('BETA_TELEMETRY_REJECTED') from None


def record(request_id, client_id, **values):
    bucket = datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:00:00Z')
    value = asdict(BetaRecord(request_id, client_id, bucket, **values))
    return validate(value)


class MetadataJournal:
    def __init__(self, path):
        self.path = Path(path)
        self.lock = threading.Lock()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.parent.chmod(0o700)

    def write(self, value):
        validated = validate(value)
        line = json.dumps(validated, ensure_ascii=True, allow_nan=False) + '\n'
        with self.lock:
            if self.path.exists() and self.path.stat().st_size > 16 * 1024 * 1024:
                raise ValueError('BETA_TELEMETRY_CAPACITY_REACHED')
            with self.path.open('a', encoding='utf-8') as stream:
                self.path.chmod(0o600)
                stream.write(line)
                stream.flush()
                os.fsync(stream.fileno())

    def records(self):
        if not self.path.exists():
            return []
        if self.path.stat().st_size > 17 * 1024 * 1024:
            raise ValueError('BETA_TELEMETRY_REJECTED')
        values = []
        with self.path.open(encoding='utf-8') as stream:
            for line in stream:
                values.append(validate(json.loads(line)))
                if len(values) > 10000:
                    raise ValueError('BETA_TELEMETRY_REJECTED')
        return values
