"""Read-only import of spending recorded by the SiriusX Prism 0.1 betas.

The beta ledgers (spend.sqlite3) hold a historical baseline plus one row per
provider dispatch. Prism copies the file to a temporary folder, reads the copy,
and records the rows so an optional total limit can include that spending.
The original file is never opened for writing.
"""
import hashlib
import os
import shutil
import sqlite3
import tempfile
from collections import Counter
from decimal import Decimal, InvalidOperation
from pathlib import Path

from .errors import Code, PrismError

MAX_BYTES = 64 * 1024 * 1024
MAX_AMOUNT = Decimal("100")
MAX_ROWS = 1_000_000


def default_location() -> Path | None:
    """Where the beta owner app kept its state on Windows."""
    base = os.environ.get("LOCALAPPDATA")
    if not base:
        return None
    path = Path(base) / "SiriusXPrism" / "state" / "spend.sqlite3"
    return path if path.is_file() else None


def _amount(value) -> str:
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError):
        raise PrismError(Code.IMPORT_INVALID) from None
    if not number.is_finite() or number < 0 or number > MAX_AMOUNT:
        raise PrismError(Code.IMPORT_INVALID)
    return str(number)


def read(path_like) -> dict:
    """Return {rows, baseline, total, sha256, dispatches} without touching the source."""
    source = Path(path_like)
    try:
        if not source.is_file() or source.stat().st_size > MAX_BYTES:
            raise PrismError(Code.IMPORT_INVALID)
        digest = hashlib.sha256(source.read_bytes()).hexdigest()
    except OSError:
        raise PrismError(Code.IMPORT_INVALID) from None
    with tempfile.TemporaryDirectory(prefix="prism-import-", ignore_cleanup_errors=True) as folder:
        copy = Path(folder) / "copy.sqlite3"
        shutil.copyfile(source, copy)
        db = None
        try:
            db = sqlite3.connect(f"file:{copy.as_posix()}?mode=ro&immutable=1", uri=True)
            tables = {name for (name,) in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if not {"dispatch", "baseline"} <= tables:
                raise PrismError(Code.IMPORT_INVALID)
            columns = [row[1] for row in db.execute("PRAGMA table_info(dispatch)")]
            if columns[:4] != ["request", "amount", "hour", "day"]:
                raise PrismError(Code.IMPORT_INVALID)
            baselines = [_amount(v) for (v,) in db.execute("SELECT amount FROM baseline")]
            if len(baselines) > 1:
                raise PrismError(Code.IMPORT_INVALID)
            seen, rows = Counter(), []
            for request, amount, hour, day in db.execute(
                    "SELECT request, amount, hour, day FROM dispatch ORDER BY rowid"):
                if type(request) is not str or len(request) > 100 or type(hour) is not int or type(day) is not int:
                    raise PrismError(Code.IMPORT_INVALID)
                key = (request, _amount(amount), hour, day)
                seen[key] += 1
                rows.append((*key, seen[key]))
                if len(rows) > MAX_ROWS:
                    raise PrismError(Code.IMPORT_INVALID)
        except sqlite3.Error:
            raise PrismError(Code.IMPORT_INVALID) from None
        finally:
            if db is not None:
                db.close()
    baseline = Decimal(baselines[0]) if baselines else Decimal(0)
    total = baseline + sum((Decimal(r[1]) for r in rows), Decimal(0))
    return {"rows": rows, "baseline": baseline, "total": total, "sha256": digest, "dispatches": len(rows)}
