"""Minimal test launcher so spawned workers do not re-import the ASGI tests."""

if __name__ == "__main__":
    from artifact_probe import run_tests
    raise SystemExit(run_tests())
