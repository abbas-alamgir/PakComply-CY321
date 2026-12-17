from django.urls import path

from . import views

urlpatterns = [
    path('dashboard', views.DashboardView.as_view()),
    path('assessments/<uuid:pk>/report', views.ReportCreateView.as_view()),
    path('reports', views.ReportListView.as_view()),
    path('reports/<uuid:pk>/download', views.ReportDownloadView.as_view()),
]
