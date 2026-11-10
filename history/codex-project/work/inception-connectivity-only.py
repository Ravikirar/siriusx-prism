"""One credential-free TCP/TLS observation. No HTTP request and no retries."""
import json
from pathlib import Path
import socket
import ssl
from time import perf_counter
import certifi

start, stage, sock = perf_counter(), 'DNS', None
result = {'kind': 'CREDENTIAL_FREE_CONNECTIVITY_ONLY', 'http_requests': 0, 'provider_api_calls': 0,
          'credentials_used': False, 'automatic_retries': 0, 'dns_ms': None, 'tcp_ms': None, 'tls_ms': None,
          'stage_completed': 'NONE', 'failure_stage': None, 'error_category': None}
try:
    now = perf_counter()
    addresses = socket.getaddrinfo('api.inceptionlabs.ai', 443, type=socket.SOCK_STREAM)
    result['dns_ms'] = (perf_counter() - now) * 1000
    result['stage_completed'] = 'DNS'
    family, kind, protocol, _, address = addresses[0]
    stage, now = 'TCP', perf_counter()
    sock = socket.socket(family, kind, protocol)
    sock.settimeout(10)
    sock.connect(address)
    result['tcp_ms'] = (perf_counter() - now) * 1000
    result['stage_completed'] = 'TCP'
    stage, now = 'TLS', perf_counter()
    context = ssl.create_default_context(cafile=certifi.where())
    context.set_alpn_protocols(['http/1.1'])
    sock = context.wrap_socket(sock, server_hostname='api.inceptionlabs.ai')
    result['tls_ms'] = (perf_counter() - now) * 1000
    result['stage_completed'] = 'TLS'
except (OSError, ssl.SSLError) as error:
    result['failure_stage'] = stage
    result['error_category'] = ('CERTIFICATE' if isinstance(error, ssl.SSLCertVerificationError) else
                                'TIMEOUT' if isinstance(error, TimeoutError) else 'CONNECTION_RESET' if
                                isinstance(error, ConnectionResetError) else 'DNS' if isinstance(error, socket.gaierror) else 'NETWORK')
finally:
    if sock is not None:
        sock.close()
    result['wall_ms'] = (perf_counter() - start) * 1000
    Path('outputs/staging-inception-rc1/run/g-stream-investigation/connectivity-only.json').write_text(
        json.dumps(result, indent=2, allow_nan=False) + '\n', encoding='utf-8')
print(json.dumps(result))
