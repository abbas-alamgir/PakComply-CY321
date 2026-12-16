"""
One error format for the whole API (BUILD_SPEC Section 12.1):

    {"error": {"code": "...", "message": "...", "fields": {...}}}

Stack traces are never returned. The request ID is in the X-Request-ID
header, and unexpected errors tell the user to quote it.
"""
from __future__ import annotations

import logging

from django.core.exceptions import PermissionDenied as DjangoPermissionDenied
from django.http import Http404
from rest_framework import exceptions, status
from rest_framework.response import Response
from rest_framework.views import exception_handler as drf_exception_handler

from . import audit

logger = logging.getLogger('pakcomply.api')


def _first_message(detail) -> str:
    if isinstance(detail, list) and detail:
        return _first_message(detail[0])
    if isinstance(detail, dict) and detail:
        return _first_message(next(iter(detail.values())))
    return str(detail)


def _code(exc, default: str) -> str:
    codes = exc.get_codes() if isinstance(exc, exceptions.APIException) else None
    if isinstance(codes, str):
        return codes
    return default


def api_exception_handler(exc, context):
    request = context.get('request')

    if isinstance(exc, Http404):
        exc = exceptions.NotFound()
    elif isinstance(exc, DjangoPermissionDenied):
        exc = exceptions.PermissionDenied()

    response = drf_exception_handler(exc, context)

    if response is None:
        request_id = getattr(request, 'request_id', '')
        logger.exception('Unhandled API error')
        return Response(
            {'error': {
                'code': 'server_error',
                'message': f'Something went wrong on our side. Quote request ID {request_id} if you contact support.',
                'fields': {},
            }},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )

    fields = {}
    if isinstance(exc, exceptions.ValidationError):
        code = 'invalid'
        if isinstance(exc.detail, dict):
            fields = {
                key: [str(item) for item in (value if isinstance(value, list) else [value])]
                for key, value in exc.detail.items()
                if key != 'non_field_errors'
            }
            non_field = exc.detail.get('non_field_errors')
            message = _first_message(non_field) if non_field else 'Some fields need fixing.'
        else:
            message = _first_message(exc.detail)
    else:
        code = _code(exc, 'error')
        message = _first_message(getattr(exc, 'detail', str(exc)))

    if isinstance(exc, exceptions.PermissionDenied) and request is not None:
        user = getattr(request, 'user', None)
        if user is not None and user.is_authenticated:
            audit.record(request, 'permission_denied', object_type='endpoint',
                         object_id=f'{request.method} {request.path}', details={'code': code})

    response.data = {'error': {'code': code, 'message': message, 'fields': fields}}
    return response
