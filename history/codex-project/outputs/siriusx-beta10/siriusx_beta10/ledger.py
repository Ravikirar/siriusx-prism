"""Owner-local reservations under the existing shared hard ceilings.

Beta.5/Beta.6 retain their private-user caps. This ledger is used only by the
single-owner Beta.10 route and never changes historical reservations.
"""
from decimal import Decimal

from siriusx_beta2.errors import BetaError, Code
from siriusx_beta6.adapter import ENDPOINT, MODEL
from siriusx_beta6.ledger import InceptionSpendLedger


class OwnerSpendLedger(InceptionSpendLedger):
    """Use the shared daily/lifetime ceilings as the single owner's ceilings."""

    def reserve_inception(self, request_id, endpoint):
        if endpoint != ENDPOINT:
            raise BetaError(Code.ROUTE, 403)
        client = self._identity(request_id)
        amount = self.config.money('maximum_request_cost_usd')
        moment = int(self.clock())
        hour, day = moment // 3600, moment // 86400
        try:
            with self._connect() as db:
                db.execute('BEGIN IMMEDIATE')
                if not db.execute('SELECT 1 FROM tenant_admission WHERE request=? AND client=?',
                                  (request_id, client)).fetchone():
                    raise BetaError(Code.SPEND_LIMIT, 429)
                # Preserve the atomic request, hourly, daily, and lifetime
                # checks, including the pinned historical reservation.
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
                # A single owner may consume the shared allowance. Tenant
                # attribution remains intact and the shared bounds still apply.
                for where, args, ceiling in (
                    ('t.client=? AND d.day=?', (client, day),
                     self.config.maximum_daily_provider_spend_usd),
                    ('t.client=?', (client,), self.config.maximum_total_provider_spend_usd),
                ):
                    current = self._sum(db.execute('SELECT d.amount FROM dispatch d '
                        'JOIN tenant_dispatch t ON t.dispatch_rowid=d.rowid WHERE ' + where, args))
                    if current + amount > Decimal(ceiling):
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
        except Exception:  # noqa: BLE001 - fixed error never includes request content
            raise BetaError(Code.SPEND_LIMIT, 429) from None

    def tenant_snapshot(self, client):
        result = super().tenant_snapshot(client)
        result['daily_cap_usd'] = self.config.maximum_daily_provider_spend_usd
        result['total_cap_usd'] = self.config.maximum_total_provider_spend_usd
        return result
