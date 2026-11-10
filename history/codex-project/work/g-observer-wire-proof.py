"""Exact frozen image; no network; unchanged 750ms policy and 30s ProviderHTTP."""
import json
import logging
import sys
import httpx
from fastapi.testclient import TestClient
from siriusx_optimizer.runtime_config import RuntimeConfig
from siriusx_optimizer.gateway.app import create_app
from siriusx_optimizer.gateway.pipeline import GatewayPipeline
from siriusx_optimizer.gateway.providers import ProviderHTTP
from siriusx_optimizer.plugins import PluginSupervisor
sys.path.insert(0, '/diagnostic')
import staging as s
import stream_trace as t
import observer_gateway as og
import checkpoint_investigation as ci


class Segments(httpx.AsyncByteStream):
    async def __aiter__(self):
        for byte in WIRE:
            yield bytes([byte])


WIRE = ('data: ' + json.dumps({'model': s.MODEL, 'choices': [{'delta': {'content': t.G.expected, 'tool_calls': None}}]}, ensure_ascii=False) +
    '\r\n\r\ndata: ' + json.dumps({'model': s.MODEL, 'choices': [], 'usage': {'prompt_tokens': 50, 'completion_tokens': 1,
        'total_tokens': 51, 'cached_input_tokens': 0, 'reasoning_tokens': 0}}) + '\n\ndata: [DONE]\n\n').encode()


def make_app(blocked, handler):
    config = RuntimeConfig.from_env({'SIRIUSX_REGISTRY_PATH': '/diagnostic/registry.json',
        'SIRIUSX_ALLOWED_ROUTES': '[["INCEPTION","mercury-2.5"]]', 'SIRIUSX_PRIVACY_STATUS': 'BLOCKED' if blocked else 'ALLOWED',
        'SIRIUSX_WORKER_CONCURRENCY': '1', 'SIRIUSX_WORKER_WARM_POOL': '2', 'SIRIUSX_QUEUE_DEPTH': '1',
        'SIRIUSX_EXECUTION_TIMEOUT_MS': '750', 'SIRIUSX_TELEMETRY_ENABLED': 'false', 'SIRIUSX_DASHBOARD_ENABLED': 'false'})
    providers, security, policy, limits = config.services()
    pipeline = GatewayPipeline(providers, security, policy, callback_supervisor=PluginSupervisor(limits),
        budgets=config.budgets, plugin_warm_workers=2)
    transport = ProviderHTTP(transport=httpx.MockTransport(handler))
    assert transport.timeout_seconds == 30 and config.execution_timeout_ms == 750
    return create_app(pipeline, provider_http=transport)


def cycle(observed):
    result, sent, timeout, expected = [], [], False, None
    async def handler(request):
        sent.append(request.content == expected)
        if timeout:
            raise httpx.ReadTimeout('TEST_DATA_SECRET_IGNORED')
        return httpx.Response(200, headers={'content-type': 'text/event-stream'}, stream=Segments())
    httpx.AsyncClient = og.observed_client if observed else og.ORIGINAL_CLIENT
    base = make_app(False, handler)
    app = og.ObserverApp(base) if observed else base
    headers = {'authorization': 'Bearer TEST_DATA_FAKE_KEY', 'content-type': 'application/json'}
    with TestClient(app, raise_server_exceptions=False) as client:
        for case in (t.G, ci.case_for({'case': 'K'}, '00000000-0000-4000-8000-000000000001'),
                     ci.case_for({'case': 'L'}, '00000000-0000-4000-8000-000000000001')):
            payload = case.payload(s.MODEL, stream=True)
            expected = httpx.Request('POST', s.PROVIDER_ENDPOINT, json=payload).content
            response = client.post('/v1/chat/completions', content=expected, headers=headers)
            result.append(response.status_code == 200 and response.content == WIRE)
            if observed:
                probe = client.get('/__staging_trace').json()['probe']
                result.append(probe['outbound_request']['canonical_bytes_match'] and
                    probe['framing']['parser_status'] == 'NONE' and probe['framing']['terminator_DONE_observed'] and
                    probe['framing']['UTF8_codepoints_span_chunks'] and 'TEST_DATA_FAKE_KEY' not in json.dumps(probe))
        timeout = True
        expected = httpx.Request('POST', s.PROVIDER_ENDPOINT, json=t.G.payload(s.MODEL, stream=True)).content
        response = client.post('/v1/chat/completions', content=expected, headers=headers)
        result.append(response.status_code == 504 and response.json()['error']['code'] == 'UPSTREAM_TIMEOUT')
        before = len(sent)
        response = client.post('/v1/chat/completions', json=t.G.payload('forbidden_model', stream=True), headers=headers)
        result.append(response.status_code == 403 and response.json()['error']['code'] == 'PROVIDER_ROUTE_FORBIDDEN' and len(sent) == before)
    blocked_base = make_app(True, handler)
    blocked = og.ObserverApp(blocked_base) if observed else blocked_base
    before = len(sent)
    with TestClient(blocked) as client:
        response = client.post('/v1/chat/completions', json=t.G.payload(s.MODEL, stream=True), headers=headers)
        result.append(response.status_code == 403 and response.json()['error']['code'] == 'PRIVACY_POLICY_BLOCKED' and len(sent) == before)
    assert len(sent) == 4 and all(sent)
    httpx.AsyncClient = og.ORIGINAL_CLIENT
    return result


if __name__ == '__main__':
    logging.disable(logging.CRITICAL)
    try:
        baseline, observed = cycle(False), cycle(True)
        result = {'frozen_image': s.IMAGE_ID, 'baseline_checks': len(baseline), 'observed_checks': len(observed),
                  'passed': all(baseline + observed), 'runtime_execution_timeout_ms': 750, 'provider_timeout_seconds': 30,
                  'callback_methods_replaced': False, 'byte_identity': all(baseline + observed),
                  'privacy_and_forbidden_route_no_forward': all(baseline + observed), 'real_provider_calls': 0}
        print(json.dumps(result), flush=True)
        raise SystemExit(0 if result['passed'] else 1)
    except Exception:
        print(json.dumps({'proof': 'FAILED', 'real_provider_calls': 0}), flush=True)
        raise SystemExit(1) from None
