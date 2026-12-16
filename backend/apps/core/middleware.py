"""
Request middleware: request IDs, session time limits and per-request
row-level security context (BUILD_SPEC Sections 12.1, 13.1, 13.2, 13.6).
"""
from __future__ import annotations

import re
import time
import uuid

from django.conf import settings
from django.contrib.auth import logout

from . import rls
from .context import request_context

_REQUEST_ID_RE = re.compile(r'^[A-Za-z0-9\-]{8,64}$')


class RequestIDMiddleware:
    """
    Gives every request an ID, returned in ``X-Request-ID`` and attached to
    every log line and error response. A well-formed incoming ID (from a load
    balancer) is reused; anything else is replaced.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        incoming = request.headers.get('X-Request-ID', '')
        request.request_id = incoming if _REQUEST_ID_RE.match(incoming) else uuid.uuid4().hex
        token = request_context.set({'request_id': request.request_id})
        try:
            response = self.get_response(request)
        finally:
            request_context.reset(token)
        response['X-Request-ID'] = request.request_id
        return response


class SessionTimeoutMiddleware:
    """
    Ends a session after ``SESSION_IDLE_TIMEOUT`` seconds without a request
    and ``SESSION_ABSOLUTE_TIMEOUT`` seconds after login, whichever is first.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = getattr(request, 'user', None)
        if user is not None and user.is_authenticated:
            now = int(time.time())
            session = request.session
            auth_at = session.get('auth_at', now)
            last = session.get('last_activity', now)
            idle_limit = getattr(settings, 'SESSION_IDLE_TIMEOUT', 30 * 60)
            absolute_limit = getattr(settings, 'SESSION_ABSOLUTE_TIMEOUT', 12 * 60 * 60)
            if now - last > idle_limit or now - auth_at > absolute_limit:
                logout(request)
                request.session_expired = True
            else:
                session.setdefault('auth_at', now)
                session['last_activity'] = now
        return self.get_response(request)


class TenantRLSMiddleware:
    """
    Sets the PostgreSQL row-level security context for the request:
    the signed-in user's tenant, or no tenant at all. Only a superuser
    using the Django admin may bypass row-level security.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if not rls.is_postgres():
            return self._with_log_context(request)
        previous = rls.get_state()
        user = getattr(request, 'user', None)
        tenant_id = ''
        bypass = False
        if user is not None and user.is_authenticated:
            tenant_id = str(user.tenant_id or '')
            bypass = bool(user.is_superuser and request.path.startswith('/admin/'))
        rls.set_state(tenant_id, bypass)
        try:
            return self._with_log_context(request)
        finally:
            rls.set_state(*previous)

    def _with_log_context(self, request):
        user = getattr(request, 'user', None)
        if user is not None and user.is_authenticated:
            ctx = dict(request_context.get() or {})
            ctx.update(user_id=str(user.pk), tenant_id=str(user.tenant_id or ''))
            token = request_context.set(ctx)
            try:
                return self.get_response(request)
            finally:
                request_context.reset(token)
        return self.get_response(request)
