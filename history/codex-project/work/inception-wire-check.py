"""Test frozen gateway wire preservation with synthetic data and no network."""
from pathlib import Path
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

sys.path.insert(0, '/verify/profile')
from corpus import CORPUS


def main():
    logging.disable(logging.CRITICAL)
    runtime = RuntimeConfig.from_env({
        'SIRIUSX_REGISTRY_PATH': '/verify/profile/registry.json',
        'SIRIUSX_ALLOWED_ROUTES': '[["INCEPTION","mercury-2.5"]]',
        'SIRIUSX_PRIVACY_STATUS': 'ALLOWED',
        'SIRIUSX_WORKER_CONCURRENCY': '1',
        'SIRIUSX_WORKER_WARM_POOL': '2',
        'SIRIUSX_EXECUTION_TIMEOUT_MS': '3000',
        'SIRIUSX_DASHBOARD_ENABLED': 'false',
        'SIRIUSX_TELEMETRY_ENABLED': 'false'})
    providers, security, policy, limits = runtime.services()
    pipeline = GatewayPipeline(providers, security, policy,
        callback_supervisor=PluginSupervisor(limits), budgets=runtime.budgets, plugin_warm_workers=2)
    expected = None
    checks = []

    async def upstream(request):
        # Compare only in memory. No raw bytes/hash enter test diagnostics.
        checks.append(request.content == expected)
        return httpx.Response(200, json={'test_data': 'MOCK_ONLY'})

    app = create_app(pipeline, provider_http=ProviderHTTP(transport=httpx.MockTransport(upstream)))
    status_checks = []
    with TestClient(app) as client, httpx.Client() as serializer:
        for stream in (False, True):
            for case in CORPUS:
                payload = case.payload('mercury-2.5', stream=stream)
                expected = serializer.build_request('POST', 'https://upstream.invalid', json=payload).content
                response = client.post('/v1/chat/completions', content=expected,
                    headers={'authorization': 'Bearer TEST_DATA_NOT_A_REAL_KEY', 'content-type': 'application/json'})
                status_checks.append(response.status_code == 200)
    result = {'scope': 'Frozen RC1 image, configured Inception registry, mocked upstream, network disabled',
              'synthetic_wire_checks': len(checks), 'expected_checks': 22,
              'exact_bytes_preserved': len(checks) == 22 and all(checks),
              'all_gateway_statuses_ok': all(status_checks), 'real_provider_calls': 0}
    print(json.dumps(result), flush=True)
    return 0 if result['exact_bytes_preserved'] and result['all_gateway_statuses_ok'] else 1


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except Exception as error:
        import traceback
        frames = traceback.extract_tb(error.__traceback__)
        print(json.dumps({'check': 'WIRE_CHECK_UNAVAILABLE', 'type': type(error).__name__,
                          'locations': [{'file': Path(frame.filename).name, 'line': frame.lineno} for frame in frames]}), flush=True)
        raise SystemExit(1) from None
