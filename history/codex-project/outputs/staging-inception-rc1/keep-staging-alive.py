"""Keep a WSL client active while the controlled Docker service is running.

WSL may stop its systemd/Docker daemon after the last interactive client exits.
Waiting for this specific container avoids changing global WSL configuration.
No credential, provider request or logging configuration is introduced.
"""
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parent
subprocess.run(["docker", "compose", "-f", str(ROOT / "compose.yaml"), "up", "-d"], check=True)
print("STAGING_HOST_ACTIVE: loopback-only container; waiting for explicit stop", flush=True)
raise SystemExit(subprocess.run(["docker", "wait", "siriusx-inception-staging-rc1-gateway-1"]).returncode)
