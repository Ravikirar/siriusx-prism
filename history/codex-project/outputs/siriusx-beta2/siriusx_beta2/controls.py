"""Durable metadata-only state and deny-by-default operational controls."""
import asyncio
import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import time
from collections import deque
from contextlib import asynccontextmanager
from decimal import Decimal
from pathlib import Path
from typing import ClassVar
from uuid import UUID

from .errors import BetaError, Code
from .fixtures import CASES
from .kdf import verifier


def private_directory(path):
    path.mkdir(parents=True, exist_ok=True)
    path.chmod(0o700)


def atomic_json(path, value):
    private_directory(path.parent)
    temporary = path.with_name(path.name + '.tmp-' + secrets.token_hex(8))
    try:
        with temporary.open('x', encoding='utf-8') as stream:
            temporary.chmod(0o600)
            json.dump(value, stream, allow_nan=False)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if temporary.exists():
            temporary.unlink()


class Controls:
    defaults: ClassVar[dict[str, bool]] = {'optimization_enabled': True, 'live_approved': False, 'shutdown': False,
                'privacy_allowed': True, 'route_allowed': True}

    def __init__(self, path):
        self.path = Path(path)
        if not self.path.exists():
            atomic_json(self.path, self.defaults)

    def read(self):
        try:
            if self.path.stat().st_size > 2048:
                raise ValueError
            value = json.loads(self.path.read_text(encoding='utf-8'))
            if set(value) != set(self.defaults) or any(type(v) is not bool for v in value.values()):
                raise ValueError
            return value
        except Exception:  # noqa: BLE001 - suppress content-bearing failure details
            raise BetaError(Code.PRIVACY, 403) from None

    def set(self, **changes):
        value = self.read()
        if set(changes) - set(value) or any(type(v) is not bool for v in changes.values()):
            raise BetaError(Code.INTERNAL)
        atomic_json(self.path, {**value, **changes})

    def check(self, *, require_live=False):
        value = self.read()
        if not value['privacy_allowed']:
            raise BetaError(Code.PRIVACY, 403)
        if not value['route_allowed']:
            raise BetaError(Code.ROUTE, 403)
        if value['shutdown']:
            raise BetaError(Code.SHUTDOWN, 503)
        if require_live and not value['live_approved']:
            raise BetaError(Code.LIVE_NOT_APPROVED, 403)
        return value


class AuthStore:
    """Only UUIDs, random salts and slow verifier hashes are persisted."""
    def __init__(self, path):
        self.path = Path(path)
        if not self.path.exists():
            atomic_json(self.path, {})

    def _read(self):
        try:
            if self.path.stat().st_size > 65536:
                raise ValueError
            entries = json.loads(self.path.read_text(encoding='utf-8'))
            if type(entries) is not dict or len(entries) > 32:
                raise ValueError
            for client, item in entries.items():
                if str(UUID(client)) != client or set(item) != {'salt', 'verifier', 'revoked', 'cases'}:
                    raise ValueError
                if (not re.fullmatch('[0-9a-f]{32}', item['salt'])
                        or not re.fullmatch('[0-9a-f]{64}', item['verifier'])
                        or type(item['revoked']) is not bool or type(item['cases']) is not list
                        or not item['cases'] or not set(item['cases']) <= set(CASES)):
                    raise ValueError
            return entries
        except Exception:  # noqa: BLE001 - suppress content-bearing failure details
            raise BetaError(Code.AUTH_REQUIRED, 401) from None

    @staticmethod
    def _hash(token, salt):
        return verifier(token,salt)

    def enroll(self, client, token, cases):
        if (str(UUID(client)) != client or type(token) is not str
                or not re.fullmatch(r'[A-Za-z0-9_-]{43,128}', token)
                or not cases or not set(cases) <= set(CASES)):
            raise BetaError(Code.AUTH_REQUIRED, 401)
        entries = self._read()
        if len(entries) >= 32 or client in entries:
            raise BetaError(Code.AUTH_REQUIRED, 401)
        salt = secrets.token_hex(16)
        entries[client] = {'salt': salt, 'verifier': self._hash(token, salt), 'revoked': False, 'cases': list(cases)}
        atomic_json(self.path, entries)

    def revoke(self, client):
        entries = self._read()
        if client not in entries:
            raise BetaError(Code.AUTH_REQUIRED, 401)
        entries[client]['revoked'] = True
        atomic_json(self.path, entries)

    def authenticate(self, header):
        try:
            if type(header) is not str or len(header) > 180:
                raise ValueError
            match = re.fullmatch(r'Bearer ([0-9a-f-]{36})\.([A-Za-z0-9_-]{43,128})', header)
            if not match:
                raise ValueError
            client, token = match.groups()
            entries = self._read()
            entry = entries.get(client)
            salt = entry['salt'] if entry else '0' * 32
            digest = self._hash(token, salt)
            if entry is None or entry['revoked'] or not hmac.compare_digest(digest, entry['verifier']):
                raise ValueError
            return client, frozenset(entry['cases'])
        except Exception:  # noqa: BLE001 - suppress content-bearing failure details
            raise BetaError(Code.AUTH_REQUIRED, 401) from None

    def authorize_client(self, client, case):
        entries = self._read()
        entry = entries.get(client)
        if entry is None or entry['revoked']:
            raise BetaError(Code.AUTH_REQUIRED, 401)
        if case not in entry['cases']:
            raise BetaError(Code.WORKLOAD_FORBIDDEN, 403)


class SpendLedger:
    """Atomic cross-process reservation. Failures retain the entire reservation.

    No invoice reconciliation or refunds are inferred from absent cache usage.
    The historical $0.20914973 remains part of the immutable $1 total cap.
    """
    def __init__(self, path, config, clock=time.time):
        self.path, self.config, self.clock = Path(path), config, clock
        private_directory(self.path.parent)
        with self._connect() as db:
            db.execute('CREATE TABLE IF NOT EXISTS dispatch (request TEXT, amount TEXT, hour INTEGER, day INTEGER)')
            db.execute('CREATE TABLE IF NOT EXISTS admission (request TEXT PRIMARY KEY, day INTEGER)')
            db.execute('CREATE TABLE IF NOT EXISTS baseline (amount TEXT)')
            rows = db.execute('SELECT amount FROM baseline').fetchall()
            if not rows:
                db.execute('INSERT INTO baseline VALUES (?)', (config.historical_reserved_usd,))
            elif len(rows) != 1 or rows[0][0] != config.historical_reserved_usd:
                raise BetaError(Code.SPEND_LIMIT, 429)
        self.path.chmod(0o600)

    def _connect(self):
        return sqlite3.connect(self.path, timeout=2)

    @staticmethod
    def _sum(rows):
        return sum((Decimal(row[0]) for row in rows), Decimal(0))

    def admit(self, request_id):
        if str(UUID(request_id)) != request_id:
            raise BetaError(Code.INTERNAL)
        day = int(self.clock()) // 86400
        with self._connect() as db:
            db.execute('BEGIN IMMEDIATE')
            if db.execute('SELECT count(*) FROM admission WHERE day=?', (day,)).fetchone()[0] >= self.config.maximum_beta_requests_per_day:
                raise BetaError(Code.RATE_LIMIT, 429)
            db.execute('INSERT INTO admission VALUES (?,?)', (request_id, day))

    def reserve(self, request_id, amount):
        if str(UUID(request_id)) != request_id or type(amount) is not Decimal or not amount.is_finite() or amount <= 0:
            raise BetaError(Code.SPEND_LIMIT, 429)
        moment = int(self.clock())
        hour, day = moment // 3600, moment // 86400
        try:
            with self._connect() as db:
                db.execute('BEGIN IMMEDIATE')
                if not db.execute('SELECT 1 FROM admission WHERE request=?', (request_id,)).fetchone():
                    raise BetaError(Code.SPEND_LIMIT, 429)
                ceilings = (
                    ('SELECT amount FROM dispatch WHERE request=?', (request_id,), self.config.maximum_request_cost_usd, Decimal(0)),
                    ('SELECT amount FROM dispatch WHERE hour=?', (hour,), self.config.maximum_hourly_provider_spend_usd, Decimal(0)),
                    ('SELECT amount FROM dispatch WHERE day=?', (day,), self.config.maximum_daily_provider_spend_usd, Decimal(0)),
                    ('SELECT amount FROM dispatch', (), self.config.maximum_total_provider_spend_usd, self.config.money('historical_reserved_usd')))
                for query, args, ceiling, inherited in ceilings:
                    if self._sum(db.execute(query, args)) + inherited + amount > Decimal(ceiling):
                        raise BetaError(Code.SPEND_LIMIT, 429)
                db.execute('INSERT INTO dispatch VALUES (?,?,?,?)', (request_id, str(amount), hour, day))
        except BetaError:
            raise
        except Exception:  # noqa: BLE001 - suppress content-bearing failure details
            raise BetaError(Code.SPEND_LIMIT, 429) from None

    def snapshot(self):
        with self._connect() as db:
            rows = db.execute('SELECT amount FROM dispatch').fetchall()
            amount = self._sum(rows)
            return {'beta_dispatches': len(rows), 'beta_reserved_usd': str(amount),
                    'lifetime_reserved_usd': str(amount + self.config.money('historical_reserved_usd')),
                    'cap_usd': self.config.maximum_total_provider_spend_usd}


class ParentLedgerGuard:
    """Fail closed if historical accounting changes after the pre-flight pin."""
    def __init__(self):
        package = Path(__file__).resolve().parent.parent
        pin_path = package / 'PARENT_LEDGER_PIN.json'
        if not pin_path.is_file():
            pin_path = Path(__file__).resolve().parent / 'PARENT_LEDGER_PIN.json'
        self.pin = json.loads(pin_path.read_text(encoding='utf-8'))
        self.path = Path(os.environ.get('SIRIUSX_PARENT_LEDGER_PATH', str(package.parent / 'STAGING_BUDGET_LEDGER.json')))

    def check(self):
        try:
            if self.path.stat().st_size > 10000:
                raise ValueError
            data = self.path.read_bytes()
            value = json.loads(data)
            if (hashlib.sha256(data).hexdigest() != self.pin['sha256']
                    or value['cumulative_attempts'] != 145
                    or Decimal(value['charged_or_reserved_usd']) != Decimal('0.20914973')
                    or Decimal(value['spending_cap_usd']) != Decimal(1)):
                raise ValueError
        except Exception:  # noqa: BLE001 - suppress content-bearing failure details
            raise BetaError(Code.SPEND_LIMIT, 429) from None


class Admission:
    """One process/service replica, bounded active and queued requests."""
    def __init__(self, config, clock=time.monotonic):
        self.config, self.clock = config, clock
        self.semaphore = asyncio.Semaphore(config.concurrency)
        self.pending = 0
        self.rates = {}

    @asynccontextmanager
    async def enter(self, client):
        times = self.rates.setdefault(client, deque())
        now = self.clock()
        while times and times[0] <= now - 60:
            times.popleft()
        if len(times) >= self.config.requests_per_minute:
            raise BetaError(Code.RATE_LIMIT, 429)
        times.append(now)
        if self.pending >= self.config.concurrency + self.config.queue_depth:
            raise BetaError(Code.CAPACITY, 503)
        self.pending += 1
        acquired = False
        try:
            try:
                await asyncio.wait_for(self.semaphore.acquire(), self.config.pending_timeout_seconds)
                acquired = True
            except TimeoutError:
                raise BetaError(Code.CAPACITY, 503) from None
            yield
        finally:
            self.pending -= 1
            if acquired:
                self.semaphore.release()
