"""Content-free container readiness probe."""
import os
from urllib.request import urlopen

try:
    port = int(os.environ.get("SIRIUSX_BIND_PORT", "8080"))
    with urlopen(f"http://127.0.0.1:{port}/health/ready", timeout=2) as response:
        healthy = response.status == 200
except Exception:
    healthy = False
raise SystemExit(0 if healthy else 1)
