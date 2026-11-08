"""Local SQLite record of requests, spending holds and optional transcripts.

Every request reserves a conservative hold before anything is sent, inside one
transaction that also checks the user's per-request, daily and monthly limits.
After the provider answers, the hold is settled to the estimated cost from the
provider's own usage counts. Failures whose billing is uncertain keep the hold.
"""
import csv
import io
import sqlite3
import threading
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

from .errors import Code, PrismError

SCHEMA = """
CREATE TABLE IF NOT EXISTS requests (
  id TEXT PRIMARY KEY,
  created_utc TEXT NOT NULL,
  local_day TEXT NOT NULL,
  local_month TEXT NOT NULL,
  provider TEXT NOT NULL,
  model TEXT NOT NULL,
  status TEXT NOT NULL,
  strategy TEXT NOT NULL DEFAULT 'NO_OP',
  reason TEXT NOT NULL DEFAULT '',
  original_tokens INTEGER,
  forwarded_tokens INTEGER,
  output_tokens INTEGER,
  thought_tokens INTEGER,
  hold_usd TEXT NOT NULL,
  charged_usd TEXT NOT NULL,
  cost_usd TEXT,
  gross_saving_usd TEXT NOT NULL DEFAULT '0',
  net_saving_usd TEXT NOT NULL DEFAULT '0',
  optimization_ms REAL NOT NULL DEFAULT 0,
  provider_ms REAL,
  error_code TEXT,
  truncated INTEGER NOT NULL DEFAULT 0,
  title TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS requests_day ON requests(local_day);
CREATE INDEX IF NOT EXISTS requests_month ON requests(local_month);
CREATE TABLE IF NOT EXISTS operations (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  request_id TEXT NOT NULL,
  created_utc TEXT NOT NULL,
  kind TEXT NOT NULL,
  http_status INTEGER
);
CREATE TABLE IF NOT EXISTS transcripts (
  request_id TEXT PRIMARY KEY,
  system TEXT NOT NULL,
  prompt TEXT NOT NULL,
  documents TEXT NOT NULL,
  response TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS legacy_rows (
  request TEXT NOT NULL, amount TEXT NOT NULL, hour INTEGER NOT NULL, day INTEGER NOT NULL,
  n INTEGER NOT NULL, PRIMARY KEY (request, amount, hour, day, n)
);
CREATE TABLE IF NOT EXISTS legacy_sources (sha256 TEXT PRIMARY KEY, imported_utc TEXT NOT NULL,
  baseline_usd TEXT NOT NULL, rows INTEGER NOT NULL);
"""

SCHEMA_VERSION = "1"
ZERO = Decimal(0)


def _now():
    return datetime.now(timezone.utc)


class Ledger:
    def __init__(self, root: Path, *, clock=_now):
        self.path = Path(root) / "prism.sqlite3"
        self._clock = clock
        self._lock = threading.RLock()
        with self._connect() as db:
            db.executescript(SCHEMA)
            db.execute("INSERT OR IGNORE INTO meta VALUES ('schema', ?)", (SCHEMA_VERSION,))
        self.recover_interrupted()

    @contextmanager
    def _connect(self):
        db = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        try:
            db.execute("PRAGMA journal_mode=DELETE")
            db.execute("PRAGMA foreign_keys=ON")
            yield db
        finally:
            db.close()

    def _local(self, moment):
        local = moment.astimezone()
        return local.strftime("%Y-%m-%d"), local.strftime("%Y-%m")

    # ----- spending -------------------------------------------------------
    @staticmethod
    def _sum(db, where, args):
        total = ZERO
        for (value,) in db.execute("SELECT charged_usd FROM requests WHERE " + where, args):
            total += Decimal(value)
        return total

    @staticmethod
    def _carried(db):
        """Spending carried over from SiriusX Prism beta ledgers (see import_legacy)."""
        baseline = ZERO
        for (value,) in db.execute("SELECT baseline_usd FROM legacy_sources"):
            baseline = max(baseline, Decimal(value))
        rows = ZERO
        for (value,) in db.execute("SELECT amount FROM legacy_rows"):
            rows += Decimal(value)
        return baseline + rows

    def _total(self, db):
        return self._carried(db) + self._sum(db, "1=1", ())

    def committed(self):
        day, month = self._local(self._clock())
        with self._lock, self._connect() as db:
            return {"today_usd": self._sum(db, "local_day=?", (day,)),
                    "month_usd": self._sum(db, "local_month=?", (month,)),
                    "total_usd": self._total(db), "carried_usd": self._carried(db)}

    def reserve(self, *, provider, model, hold: Decimal, per_request: Decimal,
                daily: Decimal, monthly: Decimal, lifetime: Decimal | None = None, title: str = "") -> str:
        if hold > per_request:
            raise PrismError(Code.BUDGET_REQUEST)
        moment = self._clock()
        day, month = self._local(moment)
        request_id = str(uuid.uuid4())
        with self._lock, self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                if self._sum(db, "local_day=?", (day,)) + hold > daily:
                    raise PrismError(Code.BUDGET_DAILY)
                if self._sum(db, "local_month=?", (month,)) + hold > monthly:
                    raise PrismError(Code.BUDGET_MONTHLY)
                if lifetime is not None and self._total(db) + hold > lifetime:
                    raise PrismError(Code.BUDGET_TOTAL)
                recent = db.execute("SELECT COUNT(*) FROM requests WHERE created_utc>=?",
                    ((moment - timedelta(seconds=60)).isoformat(),)).fetchone()[0]
                if recent >= 12:
                    raise PrismError(Code.RATE_LIMITED)
                db.execute("INSERT INTO requests (id, created_utc, local_day, local_month, provider, model,"
                           " status, hold_usd, charged_usd, title) VALUES (?,?,?,?,?,?,'PENDING',?,?,?)",
                           (request_id, moment.isoformat(), day, month, provider, model,
                            str(hold), str(hold), title[:80]))
                db.execute("COMMIT")
            except BaseException:
                db.execute("ROLLBACK")
                raise
        return request_id

    def operation(self, request_id, kind, http_status=None):
        with self._lock, self._connect() as db:
            db.execute("INSERT INTO operations (request_id, created_utc, kind, http_status) VALUES (?,?,?,?)",
                       (request_id, self._clock().isoformat(), kind, http_status))

    def settle(self, request_id, *, cost: Decimal, strategy, reason, original_tokens,
               forwarded_tokens, output_tokens, thought_tokens, gross_saving: Decimal,
               net_saving: Decimal, optimization_ms, provider_ms, truncated=False):
        with self._lock, self._connect() as db:
            db.execute("UPDATE requests SET status='OK', charged_usd=?, cost_usd=?, strategy=?, reason=?,"
                       " original_tokens=?, forwarded_tokens=?, output_tokens=?, thought_tokens=?,"
                       " gross_saving_usd=?, net_saving_usd=?, optimization_ms=?, provider_ms=?, truncated=?"
                       " WHERE id=? AND status='PENDING'",
                       (str(cost), str(cost), strategy, reason, original_tokens, forwarded_tokens,
                        output_tokens, thought_tokens, str(gross_saving), str(net_saving),
                        float(optimization_ms), provider_ms, int(bool(truncated)), request_id))

    def fail(self, request_id, *, code: str, billing_possible: bool, strategy="NO_OP",
             reason="", original_tokens=None, forwarded_tokens=None):
        """A request that may have reached the model keeps its full hold."""
        with self._lock, self._connect() as db:
            db.execute("UPDATE requests SET status=?, error_code=?, charged_usd=CASE WHEN ? THEN hold_usd"
                       " ELSE '0' END, strategy=?, reason=?, original_tokens=?, forwarded_tokens=?"
                       " WHERE id=? AND status='PENDING'",
                       ("CANCELLED" if code == Code.CANCELLED.value else "FAILED", code,
                        1 if billing_possible else 0, strategy, reason, original_tokens,
                        forwarded_tokens, request_id))

    def recover_interrupted(self):
        """Requests left PENDING by a crash keep their hold and are marked."""
        with self._lock, self._connect() as db:
            db.execute("UPDATE requests SET status='INTERRUPTED', error_code='INTERRUPTED'"
                       " WHERE status='PENDING'")

    # ----- earlier beta spending -------------------------------------------
    def import_legacy(self, rows, *, baseline: Decimal, sha256: str) -> dict:
        """Merge beta dispatch rows. Rows are a multiset union across files, so
        importing a snapshot and the ledger it grew into never counts twice."""
        with self._lock, self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                before = self._carried(db)
                for request, amount, hour, day, n in rows:
                    db.execute("INSERT OR IGNORE INTO legacy_rows VALUES (?,?,?,?,?)",
                               (request, amount, hour, day, n))
                db.execute("INSERT OR IGNORE INTO legacy_sources VALUES (?,?,?,?)",
                           (sha256, self._clock().isoformat(), str(baseline), len(rows)))
                after = self._carried(db)
                db.execute("COMMIT")
            except BaseException:
                db.execute("ROLLBACK")
                raise
        return {"added_usd": after - before, "carried_usd": after}

    def legacy_imported(self, sha256: str) -> bool:
        with self._lock, self._connect() as db:
            return db.execute("SELECT 1 FROM legacy_sources WHERE sha256=?", (sha256,)).fetchone() is not None

    # ----- transcripts ----------------------------------------------------
    def save_transcript(self, request_id, *, system, prompt, documents, response):
        import json  # noqa: PLC0415
        with self._lock, self._connect() as db:
            db.execute("INSERT OR REPLACE INTO transcripts VALUES (?,?,?,?,?)",
                       (request_id, system, prompt, json.dumps(documents, ensure_ascii=False), response))

    def transcript(self, request_id):
        import json  # noqa: PLC0415
        with self._lock, self._connect() as db:
            row = db.execute("SELECT system, prompt, documents, response FROM transcripts WHERE request_id=?",
                             (request_id,)).fetchone()
        if not row:
            return None
        return {"system": row[0], "prompt": row[1], "documents": json.loads(row[2]), "response": row[3]}

    def delete_transcripts(self):
        with self._lock, self._connect() as db:
            db.execute("DELETE FROM transcripts")
            db.execute("UPDATE requests SET title=''")
        self.vacuum()

    def delete_everything(self):
        with self._lock, self._connect() as db:
            db.execute("DELETE FROM transcripts")
            db.execute("DELETE FROM operations")
            db.execute("DELETE FROM requests")
        self.vacuum()

    def vacuum(self):
        with self._lock, self._connect() as db:
            db.execute("VACUUM")

    # ----- views ----------------------------------------------------------
    COLUMNS = ("id", "created_utc", "local_day", "provider", "model", "status", "strategy", "reason",
               "original_tokens", "forwarded_tokens", "output_tokens", "thought_tokens", "hold_usd",
               "charged_usd", "cost_usd", "gross_saving_usd", "net_saving_usd", "optimization_ms",
               "provider_ms", "error_code", "truncated", "title")

    def history(self, limit=200, offset=0):
        with self._lock, self._connect() as db:
            rows = db.execute("SELECT " + ",".join(self.COLUMNS) + ", (SELECT COUNT(*) FROM transcripts t"
                              " WHERE t.request_id=r.id) FROM requests r ORDER BY created_utc DESC LIMIT ? OFFSET ?",
                              (int(limit), int(offset))).fetchall()
        result = []
        for row in rows:
            item = dict(zip(self.COLUMNS, row[:-1]))
            item["has_transcript"] = bool(row[-1])
            item["truncated"] = bool(item["truncated"])
            result.append(item)
        return result

    def summary(self, days=30):
        today = self._clock().astimezone().date()
        start = (today - timedelta(days=days - 1)).isoformat()
        with self._lock, self._connect() as db:
            rows = db.execute("SELECT local_day, status, strategy, charged_usd, gross_saving_usd, net_saving_usd,"
                              " original_tokens, forwarded_tokens FROM requests").fetchall()
        per_day = {(today - timedelta(days=i)).isoformat(): {"spend": ZERO, "saved": ZERO, "requests": 0}
                   for i in range(days)}
        totals = {"requests": 0, "optimized": 0, "failed": 0, "tokens_removed": 0, "spend": ZERO,
                  "gross_saved": ZERO, "net_saved": ZERO, "original_tokens": 0}
        for day, status, strategy, charged, gross, net, before, after in rows:
            totals["requests"] += 1
            totals["spend"] += Decimal(charged)
            if status != "OK":
                totals["failed"] += 1
            if strategy == "DEDUPLICATE" and status == "OK":
                totals["optimized"] += 1
                totals["tokens_removed"] += (before or 0) - (after or 0)
                totals["gross_saved"] += Decimal(gross)
                totals["net_saved"] += Decimal(net)
            if status == "OK" and before:
                totals["original_tokens"] += before
            if day >= start and day in per_day:
                bucket = per_day[day]
                bucket["requests"] += 1
                bucket["spend"] += Decimal(charged)
                if strategy == "DEDUPLICATE" and status == "OK":
                    bucket["saved"] += Decimal(gross)
        series = [{"day": day, "spend": str(v["spend"]), "saved": str(v["saved"]), "requests": v["requests"]}
                  for day, v in sorted(per_day.items())]
        return {"totals": {k: (str(v) if isinstance(v, Decimal) else v) for k, v in totals.items()},
                "series": series}

    def export_csv(self) -> str:
        buffer = io.StringIO()
        writer = csv.writer(buffer)
        writer.writerow([c for c in self.COLUMNS if c != "title"])
        with self._lock, self._connect() as db:
            for row in db.execute("SELECT " + ",".join(c for c in self.COLUMNS if c != "title") +
                                  " FROM requests ORDER BY created_utc"):
                writer.writerow(row)
        return buffer.getvalue()
