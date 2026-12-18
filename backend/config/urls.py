"""
Root URL configuration.

All API routes live under /api/v1/ (BUILD_SPEC Section 12). Health checks are
at /healthz and /readyz for load balancers.
"""
from django.contrib import admin
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerSplitView

from apps.core.views import healthz, readyz

api_v1 = [
    path('', include('apps.core.urls')),
    path('', include('apps.tenancy.urls')),
    path('', include('apps.compliance.urls')),
    path('', include('apps.evidence.urls')),
    path('', include('apps.inventory.urls')),
    path('', include('apps.privacy_ops.urls')),
    path('', include('apps.reporting.urls')),
    path('', include('apps.agent.urls')),
    path('', include('apps.website.urls')),
    path('', include('apps.integrations.urls')),
    path('', include('apps.portal.urls')),
    path('schema/', SpectacularAPIView.as_view(), name='api-schema'),
    path('docs/', SpectacularSwaggerSplitView.as_view(url_name='api-schema'), name='api-docs'),
]

urlpatterns = [
    path('admin/', admin.site.urls),
    path('healthz', healthz, name='healthz'),
    path('readyz', readyz, name='readyz'),
    path('api/v1/', include(api_v1)),
]
