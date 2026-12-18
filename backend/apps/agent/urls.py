from django.urls import path

from . import views

urlpatterns = [
    path('agent/enroll-code', views.EnrollCodeView.as_view()),
    path('agent/enroll', views.EnrollView.as_view()),
    path('agent/report', views.ReportView.as_view()),
    path('devices', views.DeviceListView.as_view()),
    path('devices/<uuid:pk>/retire', views.DeviceRetireView.as_view()),
]
