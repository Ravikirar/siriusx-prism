"""One owner-local live POST through sealed Beta.3; no retries or content logs."""
import hashlib
import hmac
import json
import os
import queue
import secrets
import socket
import ssl
import sys
import threading
import time
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs
from uuid import uuid4

import httpx
import uvicorn

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'outputs'
RELEASE = OUT / 'releases/v0.1.0-beta.3'
STATE = OUT / 'siriusx-beta/run'
sys.path.insert(0, str(OUT / 'siriusx-beta3'))
sys.path.insert(1, str(OUT / 'releases/v0.1.0-beta.2/revision-5/build-src'))
sys.path.insert(2, str(OUT / 'siriusx'))
sys.path.insert(3, str(ROOT / 'work/beta2-crypto-deps'))
os.environ['SIRIUSX_PARENT_LEDGER_PATH'] = str(OUT / 'STAGING_BUDGET_LEDGER.json')

from siriusx_beta2.controls import ParentLedgerGuard  # noqa: E402
from siriusx_beta2.errors import BetaError  # noqa: E402
from siriusx_beta2.provider import GeminiProvider  # noqa: E402
from siriusx_beta2_stage7 import native_protocol, prism_gemini38_profile  # noqa: E402
from siriusx_beta3.adapter import native  # noqa: E402
from siriusx_beta3.app import create_app  # noqa: E402
from siriusx_beta3.service import OwnerService  # noqa: E402

PROMPT = 'Explain SiriusX Prism in three simple sentences for a developer.'
BODY = {'model': prism_gemini38_profile.MODEL,
        'messages': [{'role': 'user', 'content': PROMPT}],
        'temperature': 0, 'max_completion_tokens': 128, 'stream': False}


def receive_key_local():
    """One-use loopback password form; credential exists in process memory only."""
    handoff = queue.Queue(maxsize=1)
    nonce = secrets.token_urlsafe(24)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            pass

        def respond(self, code, body):
            self.send_response(code)
            self.send_header('Content-Type', 'text/html; charset=utf-8')
            self.send_header('Cache-Control', 'no-store')
            self.send_header('Referrer-Policy', 'no-referrer')
            self.send_header('Content-Security-Policy', "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'")
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.end_headers()
            self.wfile.write(body.encode('utf-8'))

        def do_GET(self):
            if self.path != '/':
                self.respond(404, 'Not found')
                return
            self.respond(200, '<!doctype html><meta charset="utf-8"><title>SiriusX owner key</title>'
                '<style>body{font:18px system-ui;max-width:34rem;margin:4rem auto;padding:1rem}'
                'input,button{font:inherit;padding:.5rem}</style>'
                '<h1>One-time owner key entry</h1><p>Enter the rotated Gemini key. It stays in '
                'runner memory and is never saved. One owner smoke request will follow.</p>'
                '<form method="post" action="/submit" autocomplete="off">'
                f'<input type="hidden" name="nonce" value="{nonce}">'
                '<label>Gemini key <input type="password" name="key" required autofocus '
                'autocomplete="off" spellcheck="false"></label> '
                '<button type="submit">Run one smoke request</button></form>')

        def do_POST(self):
            if self.path != '/submit' or self.headers.get('Host') != '127.0.0.1:8193':
                self.respond(403, 'Rejected')
                return
            try:
                size = int(self.headers.get('Content-Length', '-1'))
                if not 1 <= size <= 512 or handoff.full():
                    raise ValueError
                data = parse_qs(self.rfile.read(size).decode('ascii'), strict_parsing=True)
                if set(data) != {'nonce', 'key'} or not hmac.compare_digest(data['nonce'][0], nonce):
                    raise ValueError
                key = data['key'][0]
                if not 20 <= len(key) <= 256 or any(ord(c) < 33 or ord(c) > 126 for c in key):
                    raise ValueError
            except (ValueError, UnicodeError, KeyError, IndexError):
                self.respond(400, 'Invalid key entry')
                return
            handoff.put_nowait(key)
            self.respond(200, '<!doctype html><title>Received</title><p>Key received. '
                'You may close this tab. The one-time smoke is running.</p>')

    server = HTTPServer(('127.0.0.1', 8193), Handler)
    server.timeout = 1
    deadline = time.monotonic() + 600
    print('Open http://127.0.0.1:8193/ to enter the rotated key once.', flush=True)
    try:
        while handoff.empty() and time.monotonic() < deadline:
            server.handle_request()
        if handoff.empty():
            raise RuntimeError('RUNTIME_KEY_ENTRY_TIMEOUT')
        return handoff.get_nowait()
    finally:
        server.server_close()


def transport_stage(error):
    if isinstance(error, httpx.TimeoutException):
        return 'TIMEOUT'
    if isinstance(error, httpx.ConnectError):
        cause = error
        while cause is not None:
            if isinstance(cause, socket.gaierror):
                return 'DNS'
            if isinstance(cause, ssl.SSLError):
                return 'TLS'
            cause = cause.__cause__
        return 'TCP_CONNECT'
    if isinstance(error, httpx.WriteError):
        return 'REQUEST_WRITE'
    if isinstance(error, httpx.ReadError):
        return 'RESPONSE_BODY'
    if isinstance(error, httpx.ProtocolError):
        return 'CLIENT_PROTOCOL'
    return 'UNKNOWN'


class ObservedProvider(GeminiProvider):
    def __init__(self, expected):
        super().__init__(prism_gemini38_profile.LIMITS,
            base=prism_gemini38_profile.BASE, protocol=native_protocol)
        self.expected = expected
        self.body_parity = None
        self.provider_http_status = None
        self.transport_failure_stage = None
        self.provider_operations = 0
        self.count_latency_ms = 0.0
        original_send = self.client.send

        async def observed_send(request, *args, **kwargs):
            self.provider_operations += 1
            try:
                response = await original_send(request, *args, **kwargs)
                self.provider_http_status = response.status_code
                return response
            except httpx.TransportError as error:
                self.transport_failure_stage = transport_stage(error)
                raise
        self.client.send = observed_send

    async def count(self, body, key):
        started = time.perf_counter()
        try:
            return await super().count(body, key)
        finally:
            self.count_latency_ms += (time.perf_counter()-started)*1000

    async def generate(self, body, key, stream):
        self.body_parity = body == self.expected
        return await super().generate(body, key, stream)


def preflight():
    identity = json.loads((RELEASE / 'RELEASE_IDENTITY.json').read_text(encoding='utf-8'))
    beta2_release = OUT / 'releases/v0.1.0-beta.2/revision-5'
    beta2_identity = json.loads((beta2_release / 'RELEASE_IDENTITY.json').read_text(encoding='utf-8'))
    rc1_release = OUT / 'releases/v0.1.0-rc.1'
    rc1_identity = json.loads((rc1_release / 'RELEASE_IDENTITY.json').read_text(encoding='utf-8'))
    for source_root, manifest in (
            (OUT / 'siriusx-beta3', identity['source_sha256']),
            (beta2_release / 'build-src', beta2_identity['source_sha256']),
            (OUT / 'siriusx', rc1_identity['files_sha256'])):
        for name, expected_hash in manifest.items():
            if hashlib.sha256((source_root / name).read_bytes()).hexdigest() != expected_hash:
                raise RuntimeError('RELEASE_SOURCE_PIN_FAILED')
    if (not identity['rc1_unchanged'] or not identity['beta2_unchanged'] or
            not json.loads((RELEASE / 'gate-complete/RESULT_FINAL.json').read_text())['passed']):
        raise RuntimeError('RELEASE_IDENTITY_GATE_FAILED')
    ParentLedgerGuard().check()
    controls = json.loads((STATE / 'controls.json').read_text(encoding='utf-8'))
    if not controls['privacy_allowed'] or not controls['route_allowed']:
        raise RuntimeError('PRIVACY_OR_ROUTE_BLOCKED')
    if controls['live_approved'] or not controls['shutdown']:
        raise RuntimeError('UNEXPECTED_LIVE_CONTROL_STATE')
    with socket.socket() as probe:
        if probe.connect_ex(('127.0.0.1', 8192)) == 0:
            raise RuntimeError('OWNER_PORT_IN_USE')
    return controls


def start_server(service):
    config = uvicorn.Config(create_app(service), host='127.0.0.1', port=8192,
        access_log=False, log_config=None, lifespan='on')
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, name='owner-local-gateway', daemon=True)
    thread.start()
    deadline = time.monotonic() + 25
    while not server.started and thread.is_alive() and time.monotonic() < deadline:
        time.sleep(.05)
    if not server.started:
        server.should_exit = True
        thread.join(timeout=5)
        raise RuntimeError('LOCAL_GATEWAY_START_FAILED')
    return server, thread


def run(key=None, *, report_name='OWNER_LIVE_SMOKE_METADATA.json'):
    previous = preflight()
    if key is None:
        print('Sealed Beta.3 verified. One owner POST is prepared; the key is read only by a one-use local form.', flush=True)
        key = receive_key_local()
    if type(key) is not str or not 20 <= len(key) <= 256 or any(ord(c) < 33 or ord(c) > 126 for c in key):
        raise RuntimeError('RUNTIME_KEY_INVALID')
    owner = str(uuid4())
    token = secrets.token_urlsafe(48)
    provider = ObservedProvider(native(BODY))
    service = OwnerService(STATE, owner_client_id=owner, provider=provider, provider_key=key)
    del key
    service.auth.enroll(owner, token, ['SYN-02'])
    server = thread = None
    sent = False
    response = None
    result = {'version': '0.1.0-beta.3', 'owner_post_attempts': 0,
              'provider_operations': 0, 'provider_error': False,
              'provider_failure_stage': 'NONE', 'privacy': 'PASS'}
    try:
        # Runtime control change only; the policy and all packages stay pinned.
        service.controls.set(shutdown=False, live_approved=True, optimization_enabled=True)
        service._guard(owner)
        if service.ledger.snapshot()['cap_usd'] != '1.00':
            raise RuntimeError('SPEND_CAP_CHANGED')
        server, thread = start_server(service)
        with httpx.Client(trust_env=False, timeout=45) as client:
            health = client.get('http://127.0.0.1:8192/health/ready')
            if health.status_code != 200 or health.json()['live_approved'] is not True:
                raise RuntimeError('LOCAL_GATEWAY_NOT_READY')
            headers = {'Authorization': f'Bearer {owner}.{token}'}
            started = time.perf_counter()
            sent = True
            result['owner_post_attempts'] = 1
            response = client.post('http://127.0.0.1:8192/v1/chat/completions',
                                   headers=headers, json=BODY)
            result['http_status'] = response.status_code
            result['total_latency_ms'] = round((time.perf_counter()-started)*1000, 3)
            result['provider_http_status'] = provider.provider_http_status
            result['provider_failure_stage'] = provider.transport_failure_stage or 'NONE'
            result['provider_operations'] = provider.provider_operations
            result['provider_error'] = bool(provider.provider_http_status in (429, *range(500, 600)) or
                                            provider.transport_failure_stage)
            if response.status_code == 200:
                value = response.json()
                request_id = value['id']
                rows = [row for row in service.journal.records() if row['request_id'] == request_id]
                if len(rows) != 1:
                    raise RuntimeError('TELEMETRY_RECEIPT_MISSING')
                row = rows[0]
                usage = value['usage']
                output_tokens = usage['candidatesTokenCount'] + (usage['thoughtsTokenCount'] or 0)
                input_cost = Decimal(row['forwarded_tokens'])*service.config.money('input_usd_per_million')/1000000
                output_cost = Decimal(output_tokens)*service.config.money('output_usd_per_million')/1000000
                cost = input_cost + output_cost
                raw_completion = value['choices'][0]['message']['content']
                if not raw_completion:
                    raise RuntimeError('EMPTY_COMPLETION')
                metadata_response = client.get('http://127.0.0.1:8192/beta/metadata', headers=headers)
                if metadata_response.status_code != 200:
                    raise RuntimeError('DASHBOARD_METADATA_UNAVAILABLE')
                journal_bytes = service.journal.path.read_bytes()
                dashboard_bytes = metadata_response.content
                forbidden = (PROMPT, raw_completion, token)
                result['secret_telemetry_scan'] = 'PASS' if all(
                    item.encode() not in journal_bytes and item.encode() not in dashboard_bytes and
                    json.dumps(item, ensure_ascii=True)[1:-1].encode() not in journal_bytes and
                    json.dumps(item, ensure_ascii=True)[1:-1].encode() not in dashboard_bytes
                    for item in forbidden) and not any(
                    name in journal_bytes.lower() for name in
                    (b'authorization', b'api_key', b'"messages"', b'"content"')) else 'FAIL'
                result.update({'provider': 'GEMINI', 'model': value['model'],
                    'strategy': row['strategy'], 'reason': row['reason_code'],
                    'original_tokens': row['original_tokens'], 'forwarded_tokens': row['forwarded_tokens'],
                    'cache_state': row['cache_state'], 'optimization_latency_ms': row['optimization_ms'],
                    'provider_latency_ms': round(row['provider_ms'] + provider.count_latency_ms, 3),
                    'provider_cost_estimate_usd': str(cost),
                    'estimated_saving_usd': row['modelled_net_saving_usd'],
                    'quality': row['quality'], 'body_parity': provider.body_parity})
                if value['strategy'] != row['strategy'] or (
                        row['cache_state'] == 'CACHE_INELIGIBLE' and
                        usage['cachedContentTokenCount'] not in (None, 0)):
                    result['secret_telemetry_scan'] = 'FAIL'
                # The provider key is never stored in a report. Check its
                # absence while the service still retains it in request memory.
                secret_value = service._provider_key
                if secret_value and (secret_value.encode() in journal_bytes or
                                     secret_value.encode() in dashboard_bytes):
                    result['secret_telemetry_scan'] = 'FAIL'
                if row['strategy'] == 'NO_OP':
                    result['quality_integrity'] = 'NO_OP_BODY_PARITY_PASS' if provider.body_parity else 'FAIL'
                elif row['strategy'] == 'DEDUPLICATE':
                    result['quality_integrity'] = ('PASS' if row['quality'] == 'PASS' and
                        row['original_tokens'] > row['forwarded_tokens'] and
                        row['optimization_ms'] <= 500 and
                        Decimal(row['modelled_net_saving_usd']) > 0 else 'FAIL')
                else:
                    result['quality_integrity'] = 'FAIL'
            else:
                result['reason'] = response.json().get('error', {}).get('code', 'UNKNOWN')
                if result['provider_error']:
                    result['classification'] = ('PROVIDER_UNAVAILABLE' if provider.provider_http_status in
                        (429, *range(500, 600)) else 'TRANSPORT_FAILURE')
    finally:
        result['provider_http_status'] = provider.provider_http_status
        result['provider_failure_stage'] = provider.transport_failure_stage or 'NONE'
        result['provider_operations'] = provider.provider_operations
        result['provider_error'] = bool(provider.provider_http_status in (429, *range(500, 600)) or
                                        provider.transport_failure_stage)
        if result['provider_error']:
            result['classification'] = ('PROVIDER_UNAVAILABLE' if provider.provider_http_status in
                (429, *range(500, 600)) else 'TRANSPORT_FAILURE')
        result['spend_used_usd'] = service.ledger.snapshot()['lifetime_reserved_usd']
        result['spend_cap_usd'] = service.ledger.snapshot()['cap_usd']
        service.controls.set(**previous)
        service.auth.revoke(owner)
        if server is not None:
            server.should_exit = True
        if thread is not None:
            thread.join(timeout=10)
        # If startup failed, lifespan may not have closed the provider.
        if not service.provider.client.is_closed:
            import asyncio
            asyncio.run(service.close())
        result['dispatch_restored_off'] = (service.controls.read() == previous)
        result['owner_post_attempts'] = 1 if sent else 0
        result['smoke'] = ('PASSED' if result.get('http_status') == 200 and
            result.get('quality_integrity') in {'NO_OP_BODY_PARITY_PASS', 'PASS'} and
            result.get('secret_telemetry_scan') == 'PASS' and
            result['owner_post_attempts'] == 1 and result['dispatch_restored_off'] and
            not result['provider_error'] and Decimal(result['spend_used_usd']) <= Decimal('1.00')
            else 'BLOCKED')
        if report_name not in {'OWNER_LIVE_SMOKE_METADATA.json', 'STAGE9_SECOND_PRISM_METADATA.json'}:
            raise RuntimeError('REPORT_NAME_INVALID')
        report = OUT / 'stage9-beta3-owner' / report_name
        report.write_text(json.dumps(result, indent=2, sort_keys=True) + '\n', encoding='utf-8')
        print(json.dumps(result, sort_keys=True), flush=True)
    return result


if __name__ == '__main__':
    try:
        run()
    except BetaError as error:
        print(json.dumps({'smoke': 'STOP', 'reason': error.code.value}), flush=True)
    except Exception as error:
        # No exception messages or tracebacks: provider/HTTP libraries can
        # carry request detail. A fixed class label is safe diagnostic data.
        print(json.dumps({'smoke': 'STOP', 'exception_type': type(error).__name__}), flush=True)
