"""Temporary external observer lifecycle; always restore the original container."""
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parent
ORIGINAL = "siriusx-inception-staging-rc1-gateway-1"
OBSERVER = "siriusx-inception-g-observer-gateway-1"

try:
    subprocess.run(["docker", "stop", "-t", "25", ORIGINAL], check=True)
    subprocess.run(["docker", "compose", "-f", str(ROOT / "compose-g-observer.yaml"), "up", "-d"], check=True)
    subprocess.run(["docker", "wait", OBSERVER], check=True)
finally:
    subprocess.run(["docker", "start", ORIGINAL], check=True)
    # Keep WSL/Docker running after the diagnostic observer has exited.
    subprocess.run(["docker", "wait", ORIGINAL], check=True)
