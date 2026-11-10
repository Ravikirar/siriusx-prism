"""Fixed public errors. Never include exception text, payloads or field values."""
from enum import StrEnum


class Code(StrEnum):
    AUTH_REQUIRED = 'BETA_AUTH_REQUIRED'
    INVALID_REQUEST = 'BETA_INVALID_REQUEST'
    WORKLOAD_FORBIDDEN = 'BETA_WORKLOAD_FORBIDDEN'
    SPEND_LIMIT = 'BETA_SPEND_LIMIT_REACHED'
    CAPACITY = 'BETA_CAPACITY_EXHAUSTED'
    RATE_LIMIT = 'BETA_RATE_LIMIT_REACHED'
    LIVE_NOT_APPROVED = 'BETA_LIVE_NOT_APPROVED'
    SHUTDOWN = 'BETA_SHUTDOWN'
    PRIVACY = 'PRIVACY_POLICY_BLOCKED'
    ROUTE = 'PROVIDER_ROUTE_FORBIDDEN'
    OPTIMIZER = 'OPTIMIZER_FAILED'
    EVALUATOR = 'EVALUATOR_FAILED'
    QUALITY = 'QUALITY_BELOW_FLOOR'
    TOO_SMALL = 'TOO_FEW_DUPLICATES'
    SAVING = 'SAVING_BELOW_THRESHOLD'
    LATENCY = 'LATENCY_BUDGET_EXCEEDED'
    CACHE = 'CACHE_ECONOMICS_UNVERIFIED'
    ROLLBACK = 'OPTIMIZATION_DISABLED'
    TIMEOUT = 'UPSTREAM_TIMEOUT'
    UPSTREAM = 'UPSTREAM_FAILED'
    ACCOUNTING = 'PROVIDER_ACCOUNTING_CHANGED'
    INTERNAL = 'BETA_INTERNAL_ERROR'
    CLIENT_DISCONNECTED = 'CLIENT_DISCONNECTED'
    ACCEPTED = 'DEDUPLICATE_ACCEPTED'


class BetaError(Exception):
    def __init__(self, code: Code, status=422, *, provider_status=None):
        self.code, self.status = Code(code), status
        self.provider_status = provider_status if type(provider_status) is int else None
        super().__init__(self.code.value)
