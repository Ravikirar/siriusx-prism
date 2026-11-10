"""Atomic global and per-user reservations for a free, invited cohort."""
from contextlib import contextmanager
from contextvars import ContextVar
from decimal import Decimal
from uuid import UUID

from siriusx_beta2.errors import BetaError, Code
from siriusx_beta2_stage7 import prism_gemini38_profile as profile
from siriusx_beta2_stage7.accounting import NativeSpendLedger, classify, reservation

REQUESTS_PER_USER_PER_DAY = 10
USER_DAILY_RESERVATION_USD = Decimal('0.03')
USER_TOTAL_RESERVATION_USD = Decimal('0.10')


def _uuid(value):
    try:
        return type(value) is str and str(UUID(value)) == value
    except (TypeError, ValueError):
        return False


class TenantSpendLedger(NativeSpendLedger):
    """One SQLite transaction enforces both unchanged shared caps and user caps."""

    def __init__(self, path, config):
        super().__init__(path, config)
        self._client = ContextVar('siriusx_beta5_client', default=None)
        with self._connect() as db:
            db.execute('CREATE TABLE IF NOT EXISTS tenant_admission '
                       '(request TEXT PRIMARY KEY, client TEXT NOT NULL, day INTEGER NOT NULL)')
            db.execute('CREATE TABLE IF NOT EXISTS tenant_dispatch '
                       '(dispatch_rowid INTEGER PRIMARY KEY, client TEXT NOT NULL)')

    @contextmanager
    def bind(self, client):
        if not _uuid(client):
            raise BetaError(Code.AUTH_REQUIRED, 401)
        token = self._client.set(client)
        try:
            yield
        finally:
            self._client.reset(token)

    def _identity(self, request_id):
        client = self._client.get()
        if client is None or not _uuid(request_id):
            raise BetaError(Code.SPEND_LIMIT, 429)
        return client

    def admit(self, request_id):
        client = self._identity(request_id)
        day = int(self.clock()) // 86400
        try:
            with self._connect() as db:
                db.execute('BEGIN IMMEDIATE')
                if (db.execute('SELECT count(*) FROM admission WHERE day=?', (day,)).fetchone()[0]
                        >= self.config.maximum_beta_requests_per_day
                        or db.execute('SELECT count(*) FROM tenant_admission WHERE client=? AND day=?',
                                      (client, day)).fetchone()[0] >= REQUESTS_PER_USER_PER_DAY):
                    raise BetaError(Code.RATE_LIMIT, 429)
                db.execute('INSERT INTO admission VALUES (?,?)', (request_id, day))
                db.execute('INSERT INTO tenant_admission VALUES (?,?,?)', (request_id, client, day))
        except BetaError:
            raise
        except Exception:  # noqa: BLE001 - fixed code; never leak state
            raise BetaError(Code.SPEND_LIMIT, 429) from None

    def reserve_native(self, request_id, endpoint, input_bound):
        client = self._identity(request_id)
        amount = reservation(endpoint, input_bound, self.config)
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
                           (row.lastrowid, classify(endpoint).value, profile.MODEL))
                db.execute('INSERT INTO tenant_dispatch VALUES (?,?)', (row.lastrowid, client))
                return amount
        except BetaError:
            raise
        except Exception:  # noqa: BLE001 - fixed code; never leak state
            raise BetaError(Code.SPEND_LIMIT, 429) from None

    def tenant_snapshot(self, client):
        if not _uuid(client):
            raise BetaError(Code.AUTH_REQUIRED, 401)
        day = int(self.clock()) // 86400
        with self._connect() as db:
            requests = db.execute('SELECT count(*) FROM tenant_admission WHERE client=? AND day=?',
                                  (client, day)).fetchone()[0]
            daily = self._sum(db.execute('SELECT d.amount FROM dispatch d JOIN tenant_dispatch t '
                'ON t.dispatch_rowid=d.rowid WHERE t.client=? AND d.day=?', (client, day)))
            total = self._sum(db.execute('SELECT d.amount FROM dispatch d JOIN tenant_dispatch t '
                'ON t.dispatch_rowid=d.rowid WHERE t.client=?', (client,)))
        return {'client_id': client, 'requests_today': requests,
            'requests_per_day_cap': REQUESTS_PER_USER_PER_DAY,
            'reserved_today_usd': str(daily), 'daily_cap_usd': str(USER_DAILY_RESERVATION_USD),
            'reserved_total_usd': str(total), 'total_cap_usd': str(USER_TOTAL_RESERVATION_USD)}
