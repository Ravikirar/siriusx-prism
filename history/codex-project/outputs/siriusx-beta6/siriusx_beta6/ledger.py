"""Atomic Inception hold under the existing shared and per-tenant caps."""
from decimal import Decimal

from siriusx_beta2.errors import BetaError, Code
from siriusx_beta5.ledger import (
    USER_DAILY_RESERVATION_USD,
    USER_TOTAL_RESERVATION_USD,
    TenantSpendLedger,
)

from .adapter import ENDPOINT, MODEL


class InceptionSpendLedger(TenantSpendLedger):
    def reserve_inception(self, request_id, endpoint):
        if endpoint != ENDPOINT:
            raise BetaError(Code.ROUTE, 403)
        client = self._identity(request_id)
        # Full per-request ceiling is held before dispatch; usage-dependent
        # discounts, promotional credit, and a possible provider invoice are
        # never used to relax the owner or shared ceiling.
        amount = self.config.money('maximum_request_cost_usd')
        moment = int(self.clock())
        hour, day = moment // 3600, moment // 86400
        try:
            with self._connect() as db:
                db.execute('BEGIN IMMEDIATE')
                if not db.execute('SELECT 1 FROM tenant_admission WHERE request=? AND client=?',
                                  (request_id, client)).fetchone():
                    raise BetaError(Code.SPEND_LIMIT, 429)
                for column, value, ceiling, inherited in (
                    ('request', request_id, self.config.maximum_request_cost_usd, Decimal(0)),
                    ('hour', hour, self.config.maximum_hourly_provider_spend_usd, Decimal(0)),
                    ('day', day, self.config.maximum_daily_provider_spend_usd, Decimal(0)),
                    (None, None, self.config.maximum_total_provider_spend_usd,
                     self.config.money('historical_reserved_usd')),
                ):
                    sql = 'SELECT amount FROM dispatch' + (f' WHERE {column}=?' if column else '')
                    args = (value,) if column else ()
                    if self._sum(db.execute(sql, args)) + inherited + amount > Decimal(ceiling):
                        raise BetaError(Code.SPEND_LIMIT, 429)
                for where, args, ceiling in (
                    ('t.client=? AND d.day=?', (client, day), USER_DAILY_RESERVATION_USD),
                    ('t.client=?', (client,), USER_TOTAL_RESERVATION_USD),
                ):
                    current = self._sum(db.execute('SELECT d.amount FROM dispatch d '
                        'JOIN tenant_dispatch t ON t.dispatch_rowid=d.rowid WHERE ' + where, args))
                    if current + amount > ceiling:
                        raise BetaError(Code.SPEND_LIMIT, 429)
                db.execute('CREATE TABLE IF NOT EXISTS native_operation '
                           '(dispatch_rowid INTEGER PRIMARY KEY, classification TEXT, model TEXT)')
                row = db.execute('INSERT INTO dispatch VALUES (?,?,?,?)',
                                 (request_id, str(amount), hour, day))
                db.execute('INSERT INTO native_operation VALUES (?,?,?)',
                           (row.lastrowid, 'BILLABLE_GENERATION', MODEL))
                db.execute('INSERT INTO tenant_dispatch VALUES (?,?)', (row.lastrowid, client))
                return amount
        except BetaError:
            raise
        except Exception:  # noqa: BLE001 - fixed error cannot include content
            raise BetaError(Code.SPEND_LIMIT, 429) from None
