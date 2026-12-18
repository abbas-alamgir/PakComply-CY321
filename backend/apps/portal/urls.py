from django.urls import path
from rest_framework.routers import SimpleRouter

from . import views

router = SimpleRouter(trailing_slash=False)
router.register('auditor-grants', views.AuditorGrantViewSet, basename='auditor-grant')

urlpatterns = router.urls + [
    path('trust-page', views.TrustPageView.as_view(), name='trust-page'),
    path('public/trust/<str:slug>', views.PublicTrustView.as_view(), name='public-trust'),
    path('org/export', views.TenantExportView.as_view(), name='org-export'),
    path('org/deletion', views.TenantDeletionView.as_view(), name='org-deletion'),
]
