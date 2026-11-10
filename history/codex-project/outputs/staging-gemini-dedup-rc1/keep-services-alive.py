"""Keyless local service helper, never sends provider requests."""
import subprocess
from pathlib import Path

root = Path(__file__).resolve().parent
subprocess.run(['docker', 'compose', '-f', str(root / 'compose.yaml'), 'up', '-d'], check=True)
subprocess.run(['docker', 'wait', 'siriusx-gemini-dedup-staging-rc1-gateway-1'], check=True)
