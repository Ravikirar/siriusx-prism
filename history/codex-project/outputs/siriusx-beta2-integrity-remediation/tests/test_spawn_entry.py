"""Targeted regression for the minimal offline spawn entry."""
from pathlib import Path
import subprocess
import sys

ENTRY = Path(__file__).resolve().parents[1] / 'fast_launch.py'


def test_spawn_import_does_not_load_gateway_or_benchmark():
    code = (
        'import runpy, sys, socket; '
        'socket.socket.connect=lambda *a, **k: (_ for _ in ()).throw(AssertionError("NETWORK_FORBIDDEN")); '
        'socket.create_connection=socket.socket.connect; '
        'runpy.run_path(sys.argv[1], run_name="__mp_main__"); '
        'assert "integrity_worker" in sys.modules; '
        'assert "siriusx_beta2.app" not in sys.modules; '
        'assert not any(n.startswith(("httpx", "fastapi", "cryptography")) '
        'for n in sys.modules), "SPAWN_ENTRY_LOADED_PARENT"'
    )
    result = subprocess.run([sys.executable, '-c', code, str(ENTRY)],
                            capture_output=True, timeout=10)
    assert result.returncode == 0, 'SPAWN_ENTRY_IMPORT_FAILED'


def test_invalid_arguments_fail_before_loading_benchmark():
    code = (
        'import runpy, sys; '
        'sys.argv=[sys.argv[1], "--samples", "0", "--run", "1", "--label", "test"]; '
        'runpy.run_path(sys.argv[0], run_name="__main__")'
    )
    result = subprocess.run([sys.executable, '-c', code, str(ENTRY)],
                            capture_output=True, timeout=10)
    assert result.returncode == 2
    assert b'OFFLINE_ARGUMENT_INVALID' in result.stderr
