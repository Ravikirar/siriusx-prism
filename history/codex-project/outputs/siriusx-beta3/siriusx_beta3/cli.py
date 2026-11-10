"""Owner-local launcher. The key is accepted only through hidden runtime input."""
import argparse
import getpass
from pathlib import Path
from uuid import UUID

from .app import create_app
from .service import OwnerService


def main():
    parser = argparse.ArgumentParser(prog='siriusx-prism-owner')
    parser.add_argument('--state', type=Path, required=True)
    parser.add_argument('--owner-client-id', required=True)
    parser.add_argument('--provider', default='GEMINI')
    parser.add_argument('--model', default='gemini-3.8-flash')
    parser.add_argument('--host', default='127.0.0.1')
    parser.add_argument('--port', type=int, default=8192)
    parser.add_argument('--key-prompt', action='store_true')
    args = parser.parse_args()
    if (args.provider != 'GEMINI' or args.model != 'gemini-3.8-flash' or
            args.host != '127.0.0.1' or not 1024 <= args.port <= 65535 or
            str(UUID(args.owner_client_id)) != args.owner_client_id):
        parser.error('OWNER_LOCAL_CONFIGURATION_INVALID')
    key = getpass.getpass('Gemini owner key (hidden): ') if args.key_prompt else None
    service = OwnerService(args.state, owner_client_id=args.owner_client_id, provider_key=key)
    del key
    # The durable controls default live_approved=False. No CLI flag enables it.
    import uvicorn
    uvicorn.run(create_app(service), host=args.host, port=args.port, workers=1,
                access_log=False, log_config=None)


if __name__ == '__main__':
    main()
