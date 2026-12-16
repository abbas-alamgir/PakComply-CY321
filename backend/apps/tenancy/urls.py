from django.urls import path
from rest_framework.routers import SimpleRouter

from . import views

router = SimpleRouter(trailing_slash=False)
router.register('users', views.UserViewSet, basename='user')
router.register('invites', views.InviteViewSet, basename='invite')

urlpatterns = [
    path('auth/csrf', views.CsrfView.as_view(), name='auth-csrf'),
    path('auth/register-org', views.RegisterOrganisationView.as_view(), name='auth-register-org'),
    path('auth/login', views.LoginView.as_view(), name='auth-login'),
    path('auth/logout', views.LogoutView.as_view(), name='auth-logout'),
    path('auth/me', views.MeView.as_view(), name='auth-me'),
    path('auth/mfa/setup', views.MfaSetupView.as_view(), name='auth-mfa-setup'),
    path('auth/mfa/confirm', views.MfaConfirmView.as_view(), name='auth-mfa-confirm'),
    path('auth/mfa/verify', views.MfaVerifyView.as_view(), name='auth-mfa-verify'),
    path('auth/password/reset', views.PasswordResetRequestView.as_view(), name='auth-password-reset'),
    path('auth/password/reset/confirm', views.PasswordResetConfirmView.as_view(),
         name='auth-password-reset-confirm'),
    path('auth/invite/accept', views.InviteAcceptView.as_view(), name='auth-invite-accept'),
    path('org', views.OrganisationView.as_view(), name='org'),
    path('audit-log', views.AuditLogListView.as_view(), name='audit-log'),
] + router.urls
