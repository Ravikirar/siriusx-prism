"""Unchanged owner endpoints; Beta.8 release identity on readiness route."""
from fastapi.responses import JSONResponse
from siriusx_beta7.app import create_app as beta7_app

from .service import InceptionOwnerService


def create_app(service):
    app = beta7_app(service)
    provider = 'INCEPTION' if isinstance(service, InceptionOwnerService) else 'GEMINI'

    async def beta8_health():
        flags = service.controls.read()
        return JSONResponse({'version': '0.1.0-beta.8', 'provider': provider,
            'model': service.model, 'live_approved': flags['live_approved'],
            'shutdown': flags['shutdown'], 'private_beta': True,
            'billing': 'FREE_TESTING'}, headers={'cache-control': 'no-store'})

    app.add_api_route('/health/ready', beta8_health, methods=['GET'], include_in_schema=False)
    app.router.routes.insert(0, app.router.routes.pop())
    return app
