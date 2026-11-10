"""One-time, metadata-only Inception output-budget diagnosis; no key persistence."""
import asyncio
import getpass
import json
import logging
import os
import sqlite3
from decimal import Decimal
from pathlib import Path
from time import perf_counter
from uuid import uuid4

import httpx

logging.disable(logging.CRITICAL)
ROOT = Path(__file__).resolve().parents[1]
OUTPUTS = ROOT / 'outputs'
STATE = OUTPUTS / 'stage9-owner-live-beta5/state'
REPORT = ROOT / 'work/stage9-inception-instant.json'
os.environ['SIRIUSX_PARENT_LEDGER_PATH'] = str(OUTPUTS / 'STAGING_BUDGET_LEDGER.json')

from siriusx_beta6.adapter import ENDPOINT  # noqa: E402
import siriusx_beta6.ledger as inception_ledger  # noqa: E402
from siriusx_beta8.service import InceptionOwnerService  # noqa: E402


class NoWorker:
    def ready(self):
        return False

    def close(self):
        pass


def shape(value):
    if type(value) is not dict:
        return {'response_type': type(value).__name__}
    choices = value.get('choices')
    choice = choices[0] if type(choices) is list and len(choices) == 1 else {}
    message = choice.get('message') if type(choice) is dict else None
    message = message if type(message) is dict else {}
    usage = value.get('usage')
    usage = usage if type(usage) is dict else {}
    finish = choice.get('finish_reason') if type(choice) is dict else None
    finish = finish if finish in {'stop', 'length', 'tool_calls', 'content_filter', None} else 'OTHER'
    text = message.get('content')
    reasoning = message.get('reasoning_content')
    tools = message.get('tool_calls')
    return {'model_matches': value.get('model') == 'mercury-2.5',
        'choices_count': len(choices) if type(choices) is list else None,
        'finish_reason': finish, 'content_type': type(text).__name__,
        'visible_content_present': type(text) is str and bool(text),
        'reasoning_content_type': type(reasoning).__name__,
        'reasoning_content_present': type(reasoning) is str and bool(reasoning),
        'tool_calls_count': len(tools) if type(tools) is list else None,
        'recognized_message_fields': sorted(set(message) & {
            'role', 'content', 'reasoning_content', 'tool_calls', 'function_call', 'refusal'}),
        'unrecognized_message_field_count': len(set(message) - {
            'role', 'content', 'reasoning_content', 'tool_calls', 'function_call', 'refusal'}),
        'usage': {name: usage[name] for name in (
            'prompt_tokens', 'completion_tokens', 'total_tokens',
            'reasoning_tokens', 'cached_input_tokens') if type(usage.get(name)) is int}}


async def one(client, key, limit):
    body = {'model': 'mercury-2.5', 'messages': [{'role': 'user',
        'content': 'Explain SiriusX Prism in three simple sentences for a developer.'}],
        'temperature': 0.5, 'max_completion_tokens': limit,
        'reasoning_effort': 'instant', 'stream': False}
    started = perf_counter()
    try:
        response = await client.post(ENDPOINT, json=body,
            headers={'Authorization': 'Bearer ' + key})
        row = {'limit': limit, 'http_status': response.status_code,
            'latency_ms': round((perf_counter() - started) * 1000, 1)}
        if response.status_code == 200 and len(response.content) <= 65536:
            row.update(shape(response.json()))
        return row
    except Exception as error:  # noqa: BLE001 - do not print provider exception content
        return {'limit': limit, 'exception_type': type(error).__name__,
            'latency_ms': round((perf_counter() - started) * 1000, 1)}


async def main():
    if REPORT.exists():
        print(json.dumps({'status': 'ALREADY_RECORDED', 'new_calls': 0}))
        return
    # The owner explicitly lifted the diagnostic tenant cap. Reuse the same
    # tenant and database; never create a fresh allocation or reset the ledger.
    with sqlite3.connect(STATE / 'spend.sqlite3') as db:
        latest = db.execute('SELECT client FROM tenant_dispatch ORDER BY dispatch_rowid DESC LIMIT 1').fetchone()
    if latest is None:
        print(json.dumps({'status': 'NO_EXISTING_TENANT', 'new_calls': 0}))
        return
    identity = latest[0]
    inception_ledger.USER_DAILY_RESERVATION_USD = Decimal('0.06')
    service = InceptionOwnerService(STATE, client_ids=(identity,),
        provider_key=None, supervisor=NoWorker())
    flags = service.controls.read()
    before = service.ledger.snapshot()
    if (not flags['privacy_allowed'] or not flags['route_allowed'] or
            flags['shutdown'] or service.breaker.open or before['cap_usd'] != '1.00' or
            float(before['lifetime_reserved_usd']) + .04 > 1):
        print(json.dumps({'status': 'HARD_GATE_BLOCKED', 'new_calls': 0}))
        return
    service.parent_ledger.check()
    key = getpass.getpass('Inception diagnostic credential (hidden): ').strip()
    if not 20 <= len(key) <= 256 or any(char.isspace() for char in key):
        print(json.dumps({'status': 'CREDENTIAL_INPUT_INVALID', 'new_calls': 0}))
        return
    rows = []
    try:
        async with httpx.AsyncClient(trust_env=False, timeout=httpx.Timeout(80.0),
                                     follow_redirects=False) as client:
            for limit in (512,):
                request_id = str(uuid4())
                with service.ledger.bind(identity):
                    service.ledger.admit(request_id)
                    service.ledger.reserve_inception(request_id, ENDPOINT)
                row = await one(client, key, limit)
                rows.append(row)
                if row.get('http_status') != 200:
                    break
    finally:
        key = None
        await service.close()
    result = {'status': 'DIAGNOSTIC_COMPLETE', 'calls': len(rows), 'rows': rows,
        'previous_128_case': 'ATTEMPTED_NOT_REPEATED_METADATA_NOT_RETAINED',
        'ledger_before': before, 'ledger_after': service.ledger.snapshot()}
    REPORT.write_text(json.dumps(result, indent=2, sort_keys=True) + '\n', encoding='utf-8')
    print(json.dumps(result, sort_keys=True), flush=True)


if __name__ == '__main__':
    asyncio.run(main())
