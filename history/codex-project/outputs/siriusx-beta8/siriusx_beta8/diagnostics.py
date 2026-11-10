"""Closed metadata-only response schema failure journal."""
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock
from uuid import UUID

from .response import EXPECTS, PATHS, TOP_FIELDS, TYPES, Diagnostic

VALID_CODES = frozenset({'RESPONSE_SCHEMA_MISMATCH', 'UNSUPPORTED_TOOL_CALL'})
_LOCK = Lock()


def _uuid(value):
    return type(value) is str and str(UUID(value)) == value


def _validate(record):
    if (type(record) is not dict or set(record) != {'version', 'request_id', 'client_id',
            'timestamp_bucket', 'validation_code', 'path', 'expected_type',
            'observed_type', 'top_level_fields', 'other_top_level_field_count',
            'required_fields_present'} or record['version'] != '0.1.0-beta.8' or
            not _uuid(record['request_id']) or not _uuid(record['client_id']) or
            record['validation_code'] not in VALID_CODES or record['path'] not in PATHS or
            record['expected_type'] not in EXPECTS or record['observed_type'] not in TYPES or
            type(record['top_level_fields']) is not list or
            record['top_level_fields'] != sorted(set(record['top_level_fields'])) or
            any(field not in TOP_FIELDS for field in record['top_level_fields']) or
            type(record['other_top_level_field_count']) is not int or
            not 0 <= record['other_top_level_field_count'] <= 4096 or
            type(record['required_fields_present']) is not dict or
            set(record['required_fields_present']) != {'model', 'choices'} or
            any(type(item) is not bool for item in record['required_fields_present'].values())):
        raise ValueError('BETA8_DIAGNOSTIC_REJECTED')
    stamp = record['timestamp_bucket']
    try:
        if (type(stamp) is not str or datetime.strptime(stamp, '%Y-%m-%dT%H:00:00Z')
                .replace(tzinfo=timezone.utc).strftime('%Y-%m-%dT%H:00:00Z') != stamp):
            raise ValueError
    except ValueError:
        raise ValueError('BETA8_DIAGNOSTIC_REJECTED') from None
    return record


class DiagnosticJournal:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def write(self, request_id, client_id, diagnostic: Diagnostic):
        row = {'version': '0.1.0-beta.8', 'request_id': request_id,
            'client_id': client_id, 'timestamp_bucket': datetime.now(timezone.utc)
                .strftime('%Y-%m-%dT%H:00:00Z'), **diagnostic.as_record()}
        line = json.dumps(_validate(row), ensure_ascii=True, allow_nan=False) + '\n'
        with _LOCK:
            if self.path.exists() and self.path.stat().st_size > 16 * 1024 * 1024:
                raise ValueError('BETA8_DIAGNOSTIC_REJECTED')
            with self.path.open('a', encoding='utf-8') as handle:
                self.path.chmod(0o600)
                handle.write(line)
                handle.flush()
                os.fsync(handle.fileno())

    def records(self):
        if not self.path.exists():
            return []
        if self.path.stat().st_size > 17 * 1024 * 1024:
            raise ValueError('BETA8_DIAGNOSTIC_REJECTED')
        with self.path.open(encoding='utf-8') as handle:
            return [_validate(json.loads(line)) for line in handle]
