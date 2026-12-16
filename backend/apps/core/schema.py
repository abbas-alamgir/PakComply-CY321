"""OpenAPI schema extensions (drf-spectacular)."""
from drf_spectacular.extensions import OpenApiAuthenticationExtension


class SessionAuthenticationScheme(OpenApiAuthenticationExtension):
    target_class = 'apps.core.api.SessionAuthentication'
    name = 'sessionAuth'

    def get_security_definition(self, auto_schema):
        return {
            'type': 'apiKey',
            'in': 'cookie',
            'name': 'pakcomply_session',
            'description': 'Session cookie from /api/v1/auth/login. Unsafe methods also need the X-CSRFToken header.',
        }
