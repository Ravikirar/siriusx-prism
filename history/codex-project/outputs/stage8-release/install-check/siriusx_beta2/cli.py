"""Hidden local enrollment/provider prompt and reversible operator controls."""
import argparse
from dataclasses import asdict
import getpass
import json
import os
from pathlib import Path
import sys
from uuid import uuid4

from .config import BetaConfig
from .controls import AuthStore, Controls, atomic_json
from .fixtures import CASES


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('command', choices=('initialize', 'enroll', 'revoke', 'serve', 'rollback', 'shutdown', 'status', 'approve-live'))
    # Reuse the retained beta.1 ledger/auth/control state. A new version must
    # never reset the accumulated reservations by creating a fresh default.
    parser.add_argument('--state', default=str(Path(__file__).resolve().parents[2] / 'siriusx-beta' / 'run'))
    parser.add_argument('--client')
    args = parser.parse_args()
    state = Path(args.state).resolve()
    controls = Controls(state / 'controls.json')
    try:
        if args.command == 'initialize':
            if not (state / 'beta_config.json').exists():
                atomic_json(state / 'beta_config.json', asdict(BetaConfig()))
            AuthStore(state / 'auth-verifiers.json')
            print('BETA_INITIALIZED_NO_PROVIDER_CALLS')
        elif args.command == 'enroll':
            if not sys.stdin.isatty():
                raise ValueError
            client = str(uuid4())
            token = getpass.getpass('256-bit access token from your password manager (hidden): ')
            confirm = getpass.getpass('Repeat access token (hidden): ')
            if token != confirm:
                raise ValueError
            AuthStore(state / 'auth-verifiers.json').enroll(client, token, CASES)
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
        elif args.command == 'status':
            print(json.dumps(controls.read()))
        else:
            if not sys.stdin.isatty():
                raise ValueError
            config = BetaConfig.load(state / 'beta_config.json')
            # Prompt is ready before any provider operation; a rejected/missing
            # key is never retried. Do not accept keys in argv or write env files.
            key = os.environ.pop('GEMINI_API_KEY', None) or getpass.getpass('Dedicated Gemini beta API key (hidden): ')
            if not key or len(key) > 256 or any(ord(c) < 33 or ord(c) > 126 for c in key):
                raise ValueError
            from .app import BetaService, create_app
            import uvicorn
            service = BetaService(state, config, provider_key=key)
            del key
            host = '0.0.0.0' if os.environ.get('SIRIUSX_BETA_CONTAINER') == 'true' else '127.0.0.1'
            uvicorn.run(create_app(service), host=host, port=8191, workers=1,
                        access_log=False, log_config=None, log_level='critical')
    except Exception:
        # Suppress contexts and tracebacks even for local malformed configuration.
        print('BETA_OPERATOR_COMMAND_FAILED', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
