"""Content-blind per-tenant operations and provider-usage reconciliation."""
import json
import os
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from uuid import UUID

from siriusx_beta2.errors import Code

VERSION = '0.1.0-beta.4'
MODEL = 'gemini-3.8-flash'
STAMP = '%Y-%m-%dT%H:00:00Z'
BILLING_FIELDS = frozenset({'version', 'request_id', 'client_id', 'timestamp_bucket',
    'provider', 'model', 'prompt_tokens', 'cached_input_tokens', 'output_tokens',
    'reasoning_tokens', 'estimated_provider_cost_usd'})
EVENT_FIELDS = frozenset({'version', 'request_id', 'client_id', 'timestamp_bucket',
    'http_status', 'reason_code', 'strategy', 'latency_ms'})


def _timestamp():
    return datetime.now(timezone.utc).strftime(STAMP)


def _uuid(value):
    return type(value) is str and str(UUID(value)) == value


def _money(value):
    try:
        return type(value) is str and len(value) <= 80 and Decimal(value).is_finite() and Decimal(value) >= 0
    except (InvalidOperation, ValueError):
        return False


def validate(value, *, billing):
    try:
        if type(value) is not dict or set(value) != (BILLING_FIELDS if billing else EVENT_FIELDS):
            raise ValueError
        if value['version'] != VERSION or not _uuid(value['request_id']) or not _uuid(value['client_id']):
            raise ValueError
        stamp = value['timestamp_bucket']
        if type(stamp) is not str or datetime.strptime(stamp, STAMP).replace(tzinfo=timezone.utc).strftime(STAMP) != stamp:
            raise ValueError
        if billing:
            if value['provider'] != 'GEMINI' or value['model'] != MODEL or not _money(value['estimated_provider_cost_usd']):
                raise ValueError
            for name in ('prompt_tokens', 'cached_input_tokens', 'output_tokens', 'reasoning_tokens'):
                if type(value[name]) is not int or not 0 <= value[name] <= 10000000:
                    raise ValueError
            if value['prompt_tokens'] < value['cached_input_tokens'] or value['prompt_tokens'] == 0:
                raise ValueError
        elif (type(value['http_status']) is not int or not 100 <= value['http_status'] <= 599
              or value['reason_code'] not in {code.value for code in Code}
              or value['strategy'] not in {'NO_OP', 'DEDUPLICATE', 'UNKNOWN'}
              or type(value['latency_ms']) not in (int, float)
              or not 0 <= value['latency_ms'] <= 120000):
            raise ValueError
        return value
    except Exception:  # noqa: BLE001 - never reflect untrusted values
        raise ValueError('BETA4_METADATA_REJECTED') from None


class MetadataJournal:
    def __init__(self, path, *, billing):
        self.path = Path(path)
        self.billing = billing
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def write(self, value):
        line = json.dumps(validate(value, billing=self.billing), ensure_ascii=True, allow_nan=False) + '\n'
        if self.path.exists() and self.path.stat().st_size > 16 * 1024 * 1024:
            raise ValueError('BETA4_METADATA_REJECTED')
        with self.path.open('a', encoding='utf-8') as handle:
            self.path.chmod(0o600)
            handle.write(line)
            handle.flush()
            os.fsync(handle.fileno())

    def records(self):
        if not self.path.exists():
            return []
        if self.path.stat().st_size > 17 * 1024 * 1024:
            raise ValueError('BETA4_METADATA_REJECTED')
        with self.path.open(encoding='utf-8') as handle:
            return [validate(json.loads(line), billing=self.billing) for line in handle]


def billing_record(request_id, client_id, usage):
    prompt = usage['promptTokenCount']
    cached = usage['cachedContentTokenCount'] or 0
    output = usage['candidatesTokenCount']
    reasoning = usage['thoughtsTokenCount'] or 0
    cost = ((Decimal(prompt - cached) * Decimal('0.75')) +
            (Decimal(cached) * Decimal('0.075')) +
            (Decimal(output + reasoning) * Decimal('3.75'))) / Decimal(1000000)
    return validate({'version': VERSION, 'request_id': request_id, 'client_id': client_id,
        'timestamp_bucket': _timestamp(), 'provider': 'GEMINI', 'model': MODEL,
        'prompt_tokens': prompt, 'cached_input_tokens': cached,
        'output_tokens': output, 'reasoning_tokens': reasoning,
        'estimated_provider_cost_usd': str(cost)}, billing=True)


def event(request_id, client_id, *, http_status, reason_code, strategy='UNKNOWN', latency_ms=0):
    return validate({'version': VERSION, 'request_id': request_id, 'client_id': client_id,
        'timestamp_bucket': _timestamp(), 'http_status': http_status,
        'reason_code': reason_code, 'strategy': strategy, 'latency_ms': latency_ms}, billing=False)


def summary(success_rows, events, billing_rows):
    """Local operator aggregate; does not expose cross-tenant details via HTTP."""
    saved = sum(row['original_tokens'] - row['forwarded_tokens'] for row in success_rows)
    modeled = sum((Decimal(row['modelled_net_saving_usd']) for row in success_rows), Decimal(0))
    gross = sum((Decimal(row['gross_saving_usd']) for row in success_rows), Decimal(0))
    estimated = sum((Decimal(row['estimated_provider_cost_usd']) for row in billing_rows), Decimal(0))
    failures = sum(row['reason_code'] in {Code.UPSTREAM.value, Code.TIMEOUT.value}
                   for row in events)
    noop = sum(row['strategy'] == 'NO_OP' for row in success_rows)
    latencies = sorted(row['optimization_ms'] for row in success_rows)
    p95 = latencies[max(0, (95 * len(latencies) + 99) // 100 - 1)] if latencies else None
    cache = {state: sum(row['cache_state'] == state for row in success_rows)
             for state in ('CACHE_INELIGIBLE', 'UNKNOWN')}
    return {'requests': len(events), 'completed': len(success_rows),
        'provider_failures': failures,
        'provider_failure_rate_percent': str(Decimal(failures) * 100 / len(events)) if events else None,
        'quality_failures': sum(row['reason_code'] == Code.QUALITY.value for row in events),
        'no_op': noop,
        'no_op_rate_percent': str(Decimal(noop) * 100 / len(success_rows)) if success_rows else None,
        'tokens_avoided': saved, 'provider_gross_saving_usd': str(gross),
        'modelled_net_saving_usd': str(modeled), 'optimization_latency_p95_ms': p95,
        'cache_state_distribution': cache,
        'estimated_provider_cost_usd': str(estimated),
        'billing_coverage': bool(success_rows) and len(billing_rows) == len(success_rows)}


def reconcile(billing_rows, events, invoice, *, tolerance_usd=Decimal('0.000001')):
    """Compare operator-supplied invoice total; never call modeled cost an invoice."""
    try:
        if (type(invoice) is not dict or set(invoice) != {'provider', 'model', 'day', 'currency', 'billed_usd'}
                or invoice['provider'] != 'GEMINI' or invoice['model'] != MODEL
                or invoice['currency'] != 'USD' or not _money(invoice['billed_usd'])
                or type(tolerance_usd) is not Decimal or tolerance_usd < 0):
            raise ValueError
        day = datetime.strptime(invoice['day'], '%Y-%m-%d').replace(tzinfo=timezone.utc).strftime('%Y-%m-%d')
        if day != invoice['day']:
            raise ValueError
        matched = [validate(row, billing=True) for row in billing_rows if row['timestamp_bucket'][:10] == day]
        relevant_events = [validate(row, billing=False) for row in events if row['timestamp_bucket'][:10] == day]
        estimated = sum((Decimal(row['estimated_provider_cost_usd']) for row in matched), Decimal(0))
        billed = Decimal(invoice['billed_usd'])
        complete = bool(relevant_events) and all(row['http_status'] == 200 for row in relevant_events) and len(matched) == len(relevant_events)
        status = ('INCOMPLETE_USAGE' if not complete else
                  'MATCH' if abs(billed - estimated) <= tolerance_usd else 'VARIANCE')
        return {'status': status, 'estimated_usd': str(estimated), 'invoice_usd': str(billed),
                'difference_usd': str(billed - estimated), 'usage_receipts': len(matched),
                'events': len(relevant_events), 'tolerance_usd': str(tolerance_usd)}
    except Exception:  # noqa: BLE001 - fixed error avoids invoice data leakage
        raise ValueError('BETA4_INVOICE_REJECTED') from None
