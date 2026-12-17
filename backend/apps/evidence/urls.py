from django.urls import path

from . import views

urlpatterns = [
    path('evidence', views.EvidenceListView.as_view(), name='evidence-list'),
    path('evidence/<uuid:pk>', views.EvidenceDetailView.as_view(), name='evidence-detail'),
    path('evidence/<uuid:pk>/download', views.EvidenceDownloadLinkView.as_view(), name='evidence-download'),
    path('evidence/<uuid:pk>/file', views.EvidenceFileView.as_view(), name='evidence-file'),
]
