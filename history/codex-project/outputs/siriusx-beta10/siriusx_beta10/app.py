"""Beta.10 release identity on the inherited private owner API."""
from fastapi.responses import JSONResponse
from siriusx_beta9.app import create_app as beta9_app


def create_app(service):
    app = beta9_app(service)

    async def beta10_health():
        flags = service.controls.read()
        return JSONResponse({'version': '0.1.0-beta.10', 'provider': 'INCEPTION',
            'model': service.model, 'live_approved': flags['live_approved'],
            'shutdown': flags['shutdown'], 'private_beta': True,
            'billing': 'FREE_TESTING'}, headers={'cache-control': 'no-store'})

    app.add_api_route('/health/ready', beta10_health, methods=['GET'], include_in_schema=False)
    app.router.routes.insert(0, app.router.routes.pop())
    return app
