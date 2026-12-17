from django.urls import path

from . import views

urlpatterns = [
    path('breaches', views.BreachList.as_view()),
    path('breaches/<uuid:pk>', views.BreachDetail.as_view()),
    path('breaches/<uuid:pk>/notification-draft', views.NotificationDraftView.as_view()),
    path('breaches/<uuid:pk>/notification-draft/approve', views.NotificationApproveView.as_view()),
    path('requests', views.RequestList.as_view()),
    path('requests/<uuid:pk>', views.RequestDetail.as_view()),
    path('requests/<uuid:pk>/extend', views.RequestExtendView.as_view()),
    path('alerts', views.AlertListView.as_view()),
    path('alerts/preferences', views.AlertPreferenceView.as_view()),
    path('alerts/<uuid:pk>/read', views.AlertReadView.as_view()),
]
