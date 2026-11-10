"""Profile-only native Gemini operation accounting. No provider client/retries.

Historical dollar holds remain intact. New token-count dispatches record zero
provider dollars while still consuming an admission and a provider attempt.
"""
from decimal import Decimal
from enum import StrEnum
from uuid import UUID

from siriusx_beta2.controls import SpendLedger
from siriusx_beta2.errors import BetaError, Code

from . import prism_gemini38_profile as profile

BILLING_URL = 'https://ai.google.dev/gemini-api/docs/billing'
TOKEN_API_URL = 'https://ai.google.dev/api/tokens'
RETRIEVED_DATE = '2026-09-28'


class Operation(StrEnum):
    GENERATION = 'BILLABLE_GENERATION'
    COUNT = 'NON_BILLABLE_TOKEN_COUNT'
    OTHER = 'OTHER'


def classify(endpoint):
    # Closed exact endpoint identities; no keys/query data or other service
    # inherits the billing rule. The only supported query is fixed SSE format.
    if endpoint == profile.BASE + ':countTokens':
        return Operation.COUNT
    if endpoint in (profile.BASE + ':generateContent',
                    profile.BASE + ':streamGenerateContent?alt=sse'):
        return Operation.GENERATION
    return Operation.OTHER


def reservation(endpoint, input_bound, config=profile.LIMITS):
    operation = classify(endpoint)
    if (operation is Operation.OTHER or type(input_bound) is not int
            or not 0 < input_bound <= config.maximum_request_tokens):
        raise BetaError(Code.SPEND_LIMIT, 429)
    if operation is Operation.COUNT:
        return Decimal(0)
    # Full output AND thinking budget; no cache discount/free-tier assumption.
    return (input_bound * config.money('input_usd_per_million') +
            config.maximum_output_tokens * config.money('output_usd_per_million')) / 1000000


def retained_after_failure(endpoint, reserved, http_status=None):
    """Only documented 400/500 nonbilling releases a generation hold.

    Timeouts, protocol failures after HTTP 200 and unrecorded/other statuses
    keep the full generation hold. No historical failed hold is refunded here.
    """
    if type(reserved) is not Decimal or not reserved.is_finite() or reserved < 0:
        raise BetaError(Code.SPEND_LIMIT, 429)
    operation = classify(endpoint)
    if operation is Operation.COUNT:
        return Decimal(0)
    if operation is Operation.GENERATION and type(http_status) is int and http_status in (400, 500):
        return Decimal(0)
    return reserved


class NativeSpendLedger(SpendLedger):
    """Shares unchanged admissions/caps/history with the retained beta ledger.

    No historical adjustment reduces a spending cap. Offline reconciliation
    distinguishes provider cost from conservative holds in a separate journal.
    Generic reserve() remains conservative; only this closed native operation
    method can insert a zero-dollar dispatch. No arbitrary pricing callbacks.
    """
    def reserve_native(self, request_id, endpoint, input_bound):
        amount = reservation(endpoint, input_bound, self.config)
        if str(UUID(request_id)) != request_id:
            raise BetaError(Code.SPEND_LIMIT, 429)
        moment = int(self.clock())
        hour, day = moment // 3600, moment // 86400
        try:
            with self._connect() as db:
                db.execute('BEGIN IMMEDIATE')
                if not db.execute('SELECT 1 FROM admission WHERE request=?', (request_id,)).fetchone():
                    raise BetaError(Code.SPEND_LIMIT, 429)
                for column, value, ceiling, inherited in (
                    ('request', request_id, self.config.maximum_request_cost_usd, Decimal(0)),
                    ('hour', hour, self.config.maximum_hourly_provider_spend_usd, Decimal(0)),
                    ('day', day, self.config.maximum_daily_provider_spend_usd, Decimal(0)),
                    (None, None, self.config.maximum_total_provider_spend_usd,
                     self.config.money('historical_reserved_usd'))):
                    sql = 'SELECT amount FROM dispatch' + (f' WHERE {column}=?' if column else '')
                    args = (value,) if column else ()
                    if self._sum(db.execute(sql, args)) + inherited + amount > Decimal(ceiling):
                        raise BetaError(Code.SPEND_LIMIT, 429)
                db.execute('CREATE TABLE IF NOT EXISTS native_operation '
                           '(dispatch_rowid INTEGER PRIMARY KEY, classification TEXT, model TEXT)')
                row = db.execute('INSERT INTO dispatch VALUES (?,?,?,?)', (request_id, str(amount), hour, day))
                db.execute('INSERT INTO native_operation VALUES (?,?,?)',
                           (row.lastrowid, classify(endpoint).value, profile.MODEL))
                return amount
        except BetaError:
            raise
        except Exception:  # noqa: BLE001 - suppress content-bearing failure details
            raise BetaError(Code.SPEND_LIMIT, 429) from None
