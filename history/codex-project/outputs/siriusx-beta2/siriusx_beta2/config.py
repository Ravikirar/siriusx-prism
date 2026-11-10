"""Closed beta policy; monetary values are configured snapshots, not live prices."""
import json
from dataclasses import asdict, dataclass
from decimal import Decimal
from pathlib import Path

from .protocol import MODEL


@dataclass(frozen=True)
class BetaConfig:
    model: str = MODEL
    minimum_duplicate_tokens: int = 2000
    minimum_duplicate_ratio: str = '0.15'
    minimum_provider_gross_saving_usd: str = '0.0005'
    minimum_provider_gross_saving_percent: str = '5'
    minimum_modelled_net_saving_usd: str = '0.00025'
    minimum_modelled_net_saving_percent: str = '3'
    maximum_added_latency_ms: int = 500
    maximum_request_tokens: int = 65000
    maximum_output_tokens: int = 512
    maximum_request_cost_usd: str = '0.02'
    maximum_hourly_provider_spend_usd: str = '0.10'
    maximum_daily_provider_spend_usd: str = '0.25'
    maximum_total_provider_spend_usd: str = '1.00'
    maximum_beta_requests_per_day: int = 100
    requests_per_minute: int = 4
    concurrency: int = 1
    queue_depth: int = 2
    pending_timeout_seconds: int = 5
    worker_timeout_ms: int = 2000
    maximum_body_bytes: int = 2048
    provider_timeout_seconds: int = 30
    maximum_response_bytes: int = 65536
    input_usd_per_million: str = '0.25'
    cached_input_usd_per_million: str = '0.025'
    output_usd_per_million: str = '1.50'
    count_reservation_usd: str = '0.001'
    execution_usd_per_second: str = '0.000029'
    execution_request_fee_usd: str = '0.0000004'
    latency_penalty_usd_per_second: str = '0.001'
    historical_reserved_usd: str = '0.20914973'
    historical_provider_attempts: int = 145
    live_target: int = 100

    def __post_init__(self):
        if self.model != MODEL:
            raise ValueError('BETA_CONFIGURATION_INVALID')
        for name, value in asdict(self).items():
            if name == 'model':
                continue
            if isinstance(value, str):
                try:
                    number = Decimal(value)
                    if not number.is_finite() or number < 0 or len(value) > 32:
                        raise ValueError
                except Exception:  # noqa: BLE001 - suppress content-bearing failure details
                    raise ValueError('BETA_CONFIGURATION_INVALID') from None
            elif type(value) is not int or not 0 < value <= 1000000:
                raise ValueError('BETA_CONFIGURATION_INVALID')
        if (self.concurrency > 2 or self.queue_depth > 4 or self.provider_timeout_seconds != 30
                or self.maximum_request_tokens > 65000 or self.maximum_output_tokens > 512
                or self.maximum_body_bytes > 2048 or self.maximum_response_bytes > 65536
                or self.requests_per_minute > 10 or self.worker_timeout_ms > 5000
                or Decimal(self.minimum_duplicate_ratio) > 1
                or Decimal(self.cached_input_usd_per_million) > Decimal(self.input_usd_per_million)
                or Decimal(self.maximum_total_provider_spend_usd) > 1
                or Decimal(self.maximum_request_cost_usd) > Decimal('0.02')
                or Decimal(self.historical_reserved_usd) != Decimal('0.20914973')
                or self.historical_provider_attempts != 145):
            raise ValueError('BETA_CONFIGURATION_INVALID')

    @classmethod
    def load(cls, path: Path):
        try:
            if path.stat().st_size > 10000:
                raise ValueError
            values = json.loads(path.read_text(encoding='utf-8'))
            if type(values) is not dict or set(values) != set(asdict(cls())):
                raise ValueError
            return cls(**values)
        except Exception:  # noqa: BLE001 - suppress content-bearing failure details
            raise ValueError('BETA_CONFIGURATION_INVALID') from None

    def money(self, name):
        return Decimal(getattr(self, name))
