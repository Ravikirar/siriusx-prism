"""Unchanged owner endpoints with Beta.7 timeout metadata and release identity."""
from fastapi.responses import JSONResponse
from siriusx_beta2.errors import BetaError
from siriusx_beta5.app import create_app as gemini_app
from siriusx_beta6.app import MESSAGES
from siriusx_beta6.app import create_app as inception_app

from .deadlines import UpstreamPhaseTimeout
from .service import InceptionOwnerService


def create_app(service):
    provider = 'INCEPTION' if isinstance(service, InceptionOwnerService) else 'GEMINI'
    app = inception_app(service) if provider == 'INCEPTION' else gemini_app(service)

    async def beta7_health():
        flags = service.controls.read()
        return JSONResponse({'version': '0.1.0-beta.7', 'provider': provider,
            'model': service.model, 'live_approved': flags['live_approved'],
            'shutdown': flags['shutdown'], 'private_beta': True,
            'billing': 'FREE_TESTING'}, headers={'cache-control': 'no-store'})

    app.add_api_route('/health/ready', beta7_health, methods=['GET'], include_in_schema=False)
    app.router.routes.insert(0, app.router.routes.pop())

    async def fixed_error(_request, error: BetaError):
        code = error.stage if isinstance(error, UpstreamPhaseTimeout) else error.code.value
        message = MESSAGES.get(error.code, 'Request could not be completed.')
        return JSONResponse({'error': {'code': code, 'message': message}},
            status_code=error.status, headers={'cache-control': 'no-store'})

    app.add_exception_handler(BetaError, fixed_error)
    return app
