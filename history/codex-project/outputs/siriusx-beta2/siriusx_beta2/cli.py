"""Hidden local enrollment/provider prompt and reversible operator controls."""
import argparse
import getpass
import json
import os
import sys
from dataclasses import asdict
from pathlib import Path
from uuid import uuid4

from .config import BetaConfig
from .controls import AuthStore, Controls, atomic_json
from .fixtures import CASES


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('command', choices=('initialize', 'enroll', 'enroll-qualified', 'revoke',
        'serve', 'serve-qualified', 'rollback', 'shutdown', 'status', 'approve-live',
        'resume-local', 'enable-qualified'))
    # Reuse the retained beta.1 ledger/auth/control state. A new version must
    # never reset the accumulated reservations by creating a fresh default.
    parser.add_argument('--state')
    parser.add_argument('--client')
    args = parser.parse_args()
    if args.command == 'serve-qualified':
        parent_ledger = os.environ.get('SIRIUSX_PARENT_LEDGER_PATH')
        if (not args.state or not parent_ledger or not Path(parent_ledger).is_absolute()
                or not Path(parent_ledger).is_file()):
            print('BETA_OPERATOR_COMMAND_FAILED', file=sys.stderr)
            return 1
        required = ('controls.json', 'spend.sqlite3', 'auth-verifiers.json', 'beta_config.json')
        if not all((Path(args.state) / name).is_file() for name in required):
            print('BETA_OPERATOR_COMMAND_FAILED', file=sys.stderr)
            return 1
    state = Path(args.state or Path(__file__).resolve().parents[2] / 'siriusx-beta' / 'run').resolve()
    controls = Controls(state / 'controls.json')
    try:
        if args.command == 'initialize':
            if not (state / 'beta_config.json').exists():
                atomic_json(state / 'beta_config.json', asdict(BetaConfig()))
            AuthStore(state / 'auth-verifiers.json')
            print('BETA_INITIALIZED_NO_PROVIDER_CALLS')
        elif args.command in ('enroll', 'enroll-qualified'):
            if not sys.stdin.isatty():
                raise ValueError
            client = str(uuid4())
            token = getpass.getpass('256-bit access token from your password manager (hidden): ')
            confirm = getpass.getpass('Repeat access token (hidden): ')
            if token != confirm:
                raise ValueError
            cases = (tuple(f'SYN-{i:02d}' for i in (2, 3, 5, 6, 8, 9))
                     if args.command == 'enroll-qualified' else CASES)
            AuthStore(state / 'auth-verifiers.json').enroll(client, token, cases)
            del token, confirm
            print('BETA_CLIENT_ID=' + client)
        elif args.command == 'revoke':
            AuthStore(state / 'auth-verifiers.json').revoke(args.client)
            print('BETA_CLIENT_REVOKED')
        elif args.command == 'rollback':
            controls.set(optimization_enabled=False)
            print('BETA_NO_OP_ONLY')
        elif args.command == 'shutdown':
            controls.set(shutdown=True, optimization_enabled=False, live_approved=False)
            print('BETA_SHUTDOWN')
        elif args.command == 'approve-live':
            # Deliberate separate operator command. Never invoked by initialize,
            # serve, readiness, dashboard, tests or a successful pre-flight.
            controls.set(live_approved=True)
            print('BETA_LIVE_APPROVED')
        elif args.command == 'resume-local':
            controls.set(shutdown=False, optimization_enabled=False, live_approved=False)
            print('BETA_LOCAL_RESUMED_NO_OP_ONLY')
        elif args.command == 'enable-qualified':
            controls.check(require_live=True)
            controls.set(optimization_enabled=True)
            print('BETA_QUALIFIED_OPTIMIZATION_ENABLED')
        elif args.command == 'status':
            print(json.dumps(controls.read()))
        else:
            if not sys.stdin.isatty():
                raise ValueError
            config = BetaConfig.load(state / 'beta_config.json')
            if args.command == 'serve-qualified' and asdict(config) != asdict(BetaConfig()):
                raise ValueError
            # Prompt is ready before any provider operation; a rejected/missing
            # key is never retried. Do not accept keys in argv or write env files.
            key = (getpass.getpass('Rotated, dedicated Gemini key (hidden): ')
                   if args.command == 'serve-qualified' else
                   os.environ.pop('GEMINI_API_KEY', '') or getpass.getpass('Dedicated Gemini beta API key (hidden): '))
            if not key or len(key) > 256 or any(ord(c) < 33 or ord(c) > 126 for c in key):
                raise ValueError
            import uvicorn

            from .app import BetaService, create_app
            service: BetaService
            if args.command == 'serve-qualified':
                from .qualified_service import QualifiedBetaService
                service = QualifiedBetaService(state, provider_key=key)
                service.parent_ledger.check()
                # One-shot workers are replaced asynchronously. Keep a second
                # empty READY worker so the post-transform gate stays ready.
                service.supervisor.startup(warm_workers=2, timeout_seconds=15)
            else:
                service = BetaService(state, config, provider_key=key)
            del key
            host = '0.0.0.0' if os.environ.get('SIRIUSX_BETA_CONTAINER') == 'true' else '127.0.0.1'
            uvicorn.run(create_app(service), host=host, port=8191, workers=1,
                        access_log=False, log_config=None, log_level='critical')
    except Exception:  # noqa: BLE001 - suppress content-bearing failure details
        # Suppress contexts and tracebacks even for local malformed configuration.
        print('BETA_OPERATOR_COMMAND_FAILED', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
