"""Health checks and platform information endpoints."""
from datetime import UTC, datetime

from django.core.cache import cache
from django.db import connection
from django.http import JsonResponse
from django.views.decorators.http import require_GET
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework.decorators import api_view
from rest_framework.response import Response

API_VERSION = '1.0.0'


@require_GET
def healthz(request):
    """The process is up. No dependencies are checked and nothing is revealed."""
    return JsonResponse({'status': 'ok'})


@require_GET
def readyz(request):
    """The database and the cache answer. Used by load balancers before routing traffic."""
    checks = {}
    try:
        with connection.cursor() as cursor:
            cursor.execute('SELECT 1')
            cursor.fetchone()
        checks['database'] = 'ok'
    except Exception:  # noqa: BLE001 - report, never raise
        checks['database'] = 'error'
    try:
        cache.set('readyz', '1', 5)
        checks['cache'] = 'ok' if cache.get('readyz') == '1' else 'error'
    except Exception:  # noqa: BLE001
        checks['cache'] = 'error'
    ready = all(value == 'ok' for value in checks.values())
    return JsonResponse({'status': 'ok' if ready else 'unavailable', 'checks': checks},
                        status=200 if ready else 503)


@extend_schema(responses=OpenApiTypes.OBJECT)
@api_view(['GET'])
def api_status(request):
    """Signed-in status endpoint: confirms the frontend reaches the backend."""
    return Response({
        'status': 'online',
        'service': 'PakComply API',
        'version': API_VERSION,
        'framework': 'PDPB-2023 (draft)',
        'server_time': datetime.now(UTC).isoformat(),
    })


@extend_schema(responses=OpenApiTypes.OBJECT)
@api_view(['GET'])
def compliance_categories(request):
    """The compliance areas PakComply assesses, with their sections of the draft Bill."""
    categories = [
        {'id': 'processing', 'name': 'Lawful processing and purpose', 'sections': 's.5',
         'description': 'Lawful, fair processing for a specified purpose, registration and the DPO.'},
        {'id': 'consent', 'name': 'Consent and notice', 'sections': 's.6-8',
         'description': 'Consent, withdrawal, the privacy notice and disclosure to third parties.'},
        {'id': 'security', 'name': 'Security safeguards', 'sections': 's.9',
         'description': 'Protecting storage, equipment, personnel and data in transit.'},
        {'id': 'retention', 'name': 'Retention, accuracy and records', 'sections': 's.10-12',
         'description': 'Keeping data only as long as needed, accurately, with records of processing.'},
        {'id': 'breach', 'name': 'Breach notification', 'sections': 's.13',
         'description': 'Notifying the Commission and affected people within 72 hours.'},
        {'id': 'children', 'name': "Children's data", 'sections': 's.14',
         'description': 'Age checks, parental consent and no tracking of children.'},
        {'id': 'sensitive', 'name': 'Sensitive and critical data', 'sections': 's.15',
         'description': 'Explicit consent plus a listed condition for sensitive and critical data.'},
        {'id': 'rights', 'name': 'Data subject rights', 'sections': 's.16-29',
         'description': 'Access, correction, erasure, objection, portability and grievances.'},
        {'id': 'transfer', 'name': 'Cross-border transfer', 'sections': 's.30-32',
         'description': 'Transfers abroad and keeping critical data on servers in Pakistan.'},
    ]
    return Response({'count': len(categories), 'categories': categories})
