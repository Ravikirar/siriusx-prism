"""Minimal spawn entry for the fixed OFFLINE benchmark.

Spawned children execute this file as __mp_main__ without importing the parent
gateway/benchmark. Only the fixed internal worker is preloaded, before READY
and before any request data. The unchanged supervisor loads its normal target.
No process reuse, changed limits, alternate callback dispatch or live IO.
"""


def main():
    import argparse
    import asyncio
    import ctypes
    import importlib.util
    import logging
    from pathlib import Path
    import sys

    parser = argparse.ArgumentParser(description='Offline isolated latency benchmark')
    parser.add_argument('--samples', type=int, default=100)
    parser.add_argument('--run', type=int, required=True)
    parser.add_argument('--label', required=True)
    args = parser.parse_args()
    if not 1 <= args.samples <= 100 or args.run not in (1, 2, 3) or not args.label.replace('-', '').isalnum():
        parser.error('OFFLINE_ARGUMENT_INVALID')
    # Fixed operator-owned module. No request/configurable import path.
    path = Path(__file__).with_name('benchmark.py')
    spec = importlib.util.spec_from_file_location('offline_integrity_benchmark', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    logging.disable(logging.CRITICAL)
    awake = ctypes.windll.kernel32.SetThreadExecutionState(0x80000001) if sys.platform == 'win32' else 0
    try:
        asyncio.run(module.run(args))
    finally:
        if awake:
            ctypes.windll.kernel32.SetThreadExecutionState(0x80000000)


if __name__ == '__main__':
    main()
elif __name__ == '__mp_main__':
    from integrity_worker import transform as _fixed_transform
    assert _fixed_transform.__module__ == 'integrity_worker'
