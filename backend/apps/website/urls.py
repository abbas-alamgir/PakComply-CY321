from django.urls import path

from . import views

urlpatterns = [
    path('website/scan', views.ScanView.as_view()),
    path('website/scans', views.ScanListView.as_view()),
    path('website/scans/<uuid:pk>', views.ScanDetailView.as_view()),
]
