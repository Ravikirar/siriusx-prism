"""Only local probes guaranteed to stop before any provider dispatch."""
from pathlib import Path
import httpx
import json

OUT = Path(__file__).resolve().parents[1] / 'outputs/staging-rc1'
secret = 'SYNTHETIC_TEST_DATA_गुप्त_秘密_🔐'
fake = 'Bearer TEST_DATA_FAKE_KEY_DO_NOT_USE'
probes = []
with httpx.Client(base_url='http://127.0.0.1:8181', trust_env=False, timeout=5) as client:
    for path in ('/health/live', '/health/ready', '/version'):
        response = client.get(path)
        assert response.status_code == 200
        probes.append({'probe': path, 'http_status': response.status_code})
    requests = (
        ('missing_authorization', {}, {'model': 'gpt-4.1-mini-2025-04-14', 'messages': []}, 401, 'AUTHORIZATION_REQUIRED'),
        ('forbidden_model', {'authorization': fake}, {'model': 'FORBIDDEN_MODEL', 'messages': [{'role': 'user', 'content': secret}]}, 403, 'PROVIDER_ROUTE_FORBIDDEN'),
        ('malformed_messages', {'authorization': fake}, {'model': 'gpt-4.1-mini-2025-04-14', 'messages': secret}, 400, 'INVALID_REQUEST'),
    )
    for name, headers, payload, expected, code in requests:
        response = client.post('/v1/chat/completions', headers=headers, json=payload)
        assert response.status_code == expected and response.json()['error']['code'] == code
        assert fake not in response.text and secret not in response.text
        probes.append({'probe': name, 'http_status': response.status_code, 'reason_code': code})
report = {'local_probes': probes, 'all_passed': True, 'provider_calls': 0,
          'traffic': 'Only health/version and pre-dispatch denial probes; no paid provider requests or real keys'}
(OUT / 'LOCAL_DEPLOYMENT_PROBES.json').write_text(json.dumps(report, indent=2) + '\n')
print(json.dumps({'local_probes': len(probes), 'all_passed': True, 'provider_calls': 0}))
