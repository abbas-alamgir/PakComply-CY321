"""
Root URL configuration.

Each app exposes its own urls.py; mount new API routes under ``api/`` here.
"""
from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path('admin/', admin.site.urls),
    path('api/', include('apps.core.urls')),
]
