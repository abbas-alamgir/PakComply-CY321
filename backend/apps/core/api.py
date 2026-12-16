"""
Shared API building blocks: authentication, pagination and the tenant-scoped
viewset mixin (BUILD_SPEC Sections 12.1 and 13.2).
"""
from __future__ import annotations

from rest_framework import authentication
from rest_framework.pagination import CursorPagination


class SessionAuthentication(authentication.SessionAuthentication):
    """
    DRF session authentication with CSRF checks, answering 401 (not 403)
    when nobody is signed in, so the frontend can tell "sign in" apart from
    "not allowed".
    """

    def authenticate_header(self, request):
        return 'Session'


class DefaultCursorPagination(CursorPagination):
    page_size = 50
    max_page_size = 200
    page_size_query_param = 'page_size'
    ordering = '-created_at'


class TenantScopedMixin:
    """
    For viewsets over tenant-owned models: the queryset is always filtered to
    the signed-in user's tenant, and new objects are created in it. Another
    tenant's object ID therefore returns 404, never the object.
    """

    def get_queryset(self):
        queryset = super().get_queryset()
        return queryset.filter(tenant_id=self.request.user.tenant_id)

    def perform_create(self, serializer):
        serializer.save(tenant=self.request.user.tenant)
