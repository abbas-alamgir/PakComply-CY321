"""
Phase 0 API: sign-in with MFA, registration, password reset, invites, users,
the organisation and the audit log (BUILD_SPEC Sections 12 and 13.1).
"""
from __future__ import annotations

import time

from django.conf import settings
from django.contrib.auth import login, logout
from django.contrib.auth.tokens import default_token_generator
from django.db import transaction
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.utils.encoding import force_str
from django.utils.http import urlsafe_base64_decode
from django.views.decorators.csrf import csrf_protect, ensure_csrf_cookie
from rest_framework import generics, mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core import audit, rls
from apps.core.api import DefaultCursorPagination, TenantScopedMixin
from apps.core.crypto import decrypt_str, encrypt_str
from apps.core.permissions import (
    ADMIN,
    DPO,
    AuditorReadOnly,
    IsTenantMember,
    role_required,
)

from . import services
from .models import AuditLog, Invite, Tenant, User, hash_token
from .serializers import (
    AuditLogSerializer,
    InviteAcceptSerializer,
    InviteCreateSerializer,
    InviteSerializer,
    LoginSerializer,
    MeSerializer,
    MfaCodeSerializer,
    OrganisationSerializer,
    PasswordResetConfirmSerializer,
    PasswordResetRequestSerializer,
    RegisterOrganisationSerializer,
    UserSerializer,
    _validate_new_password,
)

INVALID_LOGIN = 'Wrong email address or password.'
LOCKED_LOGIN = 'Too many failed sign-in attempts. Wait 15 minutes, then try again.'


def _error(code: str, message: str, http_status: int) -> Response:
    return Response({'error': {'code': code, 'message': message, 'fields': {}}}, status=http_status)


def _start_session(request, user) -> None:
    """Sign the user in. ``login`` rotates the session key (no session fixation)."""
    login(request, user, backend='django.contrib.auth.backends.ModelBackend')
    now = int(time.time())
    request.session['auth_at'] = now
    request.session['last_activity'] = now
    request.session.pop('mfa_pending', None)


class AuthView(APIView):
    """Base for sign-in endpoints: open to anonymous users, throttled, CSRF-checked."""

    permission_classes = [AllowAny]
    throttle_scope = 'auth'

    @method_decorator(csrf_protect)
    def dispatch(self, request, *args, **kwargs):
        return super().dispatch(request, *args, **kwargs)


@method_decorator(ensure_csrf_cookie, name='dispatch')
class CsrfView(APIView):
    """Sets the CSRF cookie the frontend sends back in the X-CSRFToken header."""

    serializer_class = None

    permission_classes = [AllowAny]

    def get(self, request):
        return Response({'detail': 'CSRF cookie set.'})


class RegisterOrganisationView(AuthView):
    serializer_class = RegisterOrganisationSerializer

    def post(self, request):
        serializer = RegisterOrganisationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        audit.record(request, 'organisation_registered', obj=user.tenant, actor=user, tenant=user.tenant)
        _start_session(request, user)
        audit.record(request, 'login_succeeded', obj=user, actor=user, tenant=user.tenant)
        return Response({'user': MeSerializer(user).data}, status=status.HTTP_201_CREATED)


class LoginView(AuthView):
    serializer_class = LoginSerializer

    def post(self, request):
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        email = serializer.validated_data['email'].strip().lower()
        password = serializer.validated_data['password']

        if services.is_locked(email):
            return _error('locked', LOCKED_LOGIN, status.HTTP_429_TOO_MANY_REQUESTS)

        user = User.objects.filter(email__iexact=email).select_related('tenant').first()
        if user is None:
            # Spend the same time hashing as for a real account.
            User().set_password(password)
            valid = False
        else:
            valid = user.check_password(password) and user.is_active and user.status == 'active'

        if not valid:
            locked_now = services.register_failure(email)
            if user is not None:
                audit.record(request, 'login_failed', obj=user, actor=user, tenant=user.tenant)
                if locked_now:
                    audit.record(request, 'account_locked', obj=user, actor=user, tenant=user.tenant)
            else:
                audit.record(request, 'login_failed', object_type='account', object_id='unknown')
            return _error('invalid_credentials', INVALID_LOGIN, status.HTTP_400_BAD_REQUEST)

        services.clear_failures(email)
        if user.mfa_enabled:
            request.session.cycle_key()
            request.session['mfa_pending'] = {'user_id': str(user.pk), 'at': int(time.time())}
            return Response({'mfa_required': True})

        _start_session(request, user)
        audit.record(request, 'login_succeeded', obj=user, actor=user, tenant=user.tenant)
        return Response({'mfa_required': False, 'user': MeSerializer(user).data})


class MfaVerifyView(AuthView):
    """Second step of sign-in for accounts with MFA."""

    serializer_class = MfaCodeSerializer

    def post(self, request):
        pending = request.session.get('mfa_pending') or {}
        if not pending or int(time.time()) - pending.get('at', 0) > settings.MFA_PENDING_SECONDS:
            request.session.pop('mfa_pending', None)
            return _error('mfa_expired', 'Your sign-in timed out. Enter your email and password again.',
                          status.HTTP_400_BAD_REQUEST)

        serializer = MfaCodeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = User.objects.filter(pk=pending['user_id'], is_active=True, status='active').first()
        if user is None:
            request.session.pop('mfa_pending', None)
            return _error('mfa_expired', 'Your sign-in timed out. Enter your email and password again.',
                          status.HTTP_400_BAD_REQUEST)
        if services.is_locked(user.email):
            return _error('locked', LOCKED_LOGIN, status.HTTP_429_TOO_MANY_REQUESTS)

        code = serializer.validated_data.get('code')
        recovery = serializer.validated_data.get('recovery_code')
        ok = services.verify_totp(user, code) if code else services.use_recovery_code(user, recovery)
        if not ok:
            locked_now = services.register_failure(user.email)
            audit.record(request, 'mfa_failed', obj=user, actor=user, tenant=user.tenant)
            if locked_now:
                request.session.pop('mfa_pending', None)
                audit.record(request, 'account_locked', obj=user, actor=user, tenant=user.tenant)
            return _error('invalid_code', 'That code is not correct. Check your authenticator app and try again.',
                          status.HTTP_400_BAD_REQUEST)

        services.clear_failures(user.email)
        _start_session(request, user)
        audit.record(request, 'login_succeeded', obj=user, actor=user, tenant=user.tenant,
                     details={'mfa': 'recovery_code' if recovery and not code else 'totp'})
        return Response({'user': MeSerializer(user).data})


class LogoutView(APIView):
    serializer_class = None
    permission_classes = [IsAuthenticated]

    def post(self, request):
        audit.record(request, 'logout', obj=request.user)
        logout(request)
        return Response(status=status.HTTP_204_NO_CONTENT)


class MeView(APIView):
    """The signed-in user. Allowed before MFA setup so the app can ask for it."""

    serializer_class = MeSerializer

    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(MeSerializer(request.user).data)


class MfaSetupView(APIView):
    """Start MFA setup: returns a new secret and QR code. Not active until confirmed."""

    serializer_class = None

    permission_classes = [IsAuthenticated]
    throttle_scope = 'auth'

    def post(self, request):
        user = request.user
        if user.mfa_enabled:
            return _error('mfa_already_enabled', 'Multi-factor authentication is already on.',
                          status.HTTP_400_BAD_REQUEST)
        secret = services.new_mfa_secret()
        request.session['mfa_setup_secret'] = encrypt_str(secret)
        uri = services.provisioning_uri(user, secret)
        return Response({'secret': secret, 'otpauth_uri': uri, 'qr_svg': services.qr_svg_data_uri(uri)})


class MfaConfirmView(APIView):
    """Finish MFA setup with a code from the app. Returns one-time recovery codes once."""

    serializer_class = MfaCodeSerializer

    permission_classes = [IsAuthenticated]
    throttle_scope = 'auth'

    def post(self, request):
        user = request.user
        encrypted = request.session.get('mfa_setup_secret')
        if not encrypted:
            return _error('mfa_setup_missing', 'Start multi-factor setup again.', status.HTTP_400_BAD_REQUEST)
        serializer = MfaCodeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        candidate = User(pk=user.pk, mfa_secret_enc=encrypted)
        if not services.verify_totp(candidate, serializer.validated_data.get('code')):
            return _error('invalid_code', 'That code is not correct. Check your authenticator app and try again.',
                          status.HTTP_400_BAD_REQUEST)

        user.mfa_secret_enc = encrypt_str(decrypt_str(encrypted))
        user.mfa_enabled = True
        codes = services.issue_recovery_codes(user)
        user.save(update_fields=['mfa_secret_enc', 'mfa_enabled', 'mfa_recovery_codes'])
        request.session.pop('mfa_setup_secret', None)
        audit.record(request, 'mfa_enabled', obj=user)
        return Response({'recovery_codes': codes, 'user': MeSerializer(user).data})


class PasswordResetRequestView(AuthView):
    serializer_class = PasswordResetRequestSerializer
    MESSAGE = 'If an account uses that email address, we have sent it a link to reset the password.'

    def post(self, request):
        serializer = PasswordResetRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        email = serializer.validated_data['email'].strip().lower()
        user = User.objects.filter(email__iexact=email, is_active=True, status='active').first()
        if user is not None:
            services.send_password_reset(user)
            audit.record(request, 'password_reset_requested', obj=user, actor=user, tenant=user.tenant)
        return Response({'detail': self.MESSAGE})


class PasswordResetConfirmView(AuthView):
    serializer_class = PasswordResetConfirmSerializer
    INVALID = 'This reset link is invalid or has expired. Ask for a new one.'

    def post(self, request):
        serializer = PasswordResetConfirmSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        try:
            user_pk = force_str(urlsafe_base64_decode(data['uid']))
            user = User.objects.get(pk=user_pk, is_active=True)
        except Exception:  # noqa: BLE001 - any bad uid is just an invalid link
            return _error('invalid_link', self.INVALID, status.HTTP_400_BAD_REQUEST)
        if not default_token_generator.check_token(user, data['token']):
            return _error('invalid_link', self.INVALID, status.HTTP_400_BAD_REQUEST)

        try:
            _validate_new_password(data['password'], user=user)
        except ValidationError as exc:
            raise ValidationError({'password': exc.detail}) from exc
        user.set_password(data['password'])
        user.password_changed_at = timezone.now()
        user.save(update_fields=['password', 'password_changed_at'])
        services.clear_failures(user.email)
        audit.record(request, 'password_reset_completed', obj=user, actor=user, tenant=user.tenant)
        return Response({'detail': 'Your password has been changed. Sign in with the new password.'})


class InviteAcceptView(AuthView):
    serializer_class = InviteAcceptSerializer
    INVALID = 'This invitation is invalid, has expired or was already used. Ask your admin for a new one.'

    def post(self, request):
        serializer = InviteAcceptSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        with rls.rls_bypass():
            invite = Invite.all_objects.select_related('tenant').filter(token_hash=hash_token(data['token'])).first()
        if invite is None or not invite.is_usable:
            return _error('invalid_invite', self.INVALID, status.HTTP_400_BAD_REQUEST)
        if User.objects.filter(email__iexact=invite.email).exists():
            return _error('invalid_invite', self.INVALID, status.HTTP_400_BAD_REQUEST)

        candidate = User(email=invite.email, name=data['name'])
        try:
            _validate_new_password(data['password'], user=candidate)
        except ValidationError as exc:
            raise ValidationError({'password': exc.detail}) from exc

        with rls.tenant_scope(invite.tenant), transaction.atomic():
            user = User.objects.create_user(
                username=invite.email, email=invite.email, password=data['password'],
                name=data['name'].strip(), tenant=invite.tenant, role=invite.role,
            )
            invite.accepted_at = timezone.now()
            invite.save(update_fields=['accepted_at', 'updated_at'])
        audit.record(request, 'invite_accepted', obj=invite, actor=user, tenant=invite.tenant)
        _start_session(request, user)
        return Response({'user': MeSerializer(user).data}, status=status.HTTP_201_CREATED)


# --- Organisation, users, invites, audit log -----------------------------------

class OrganisationView(generics.RetrieveUpdateAPIView):
    """GET for every member; PATCH for admins."""

    serializer_class = OrganisationSerializer
    permission_classes = [IsTenantMember, AuditorReadOnly,
                          role_required(ADMIN, read_roles=('admin', 'dpo', 'engineer', 'employee', 'auditor'))]
    http_method_names = ['get', 'patch', 'head', 'options']

    def get_object(self):
        return Tenant.objects.get(pk=self.request.user.tenant_id)

    def perform_update(self, serializer):
        before = OrganisationSerializer(serializer.instance).data
        tenant = serializer.save()
        changed = {k: v for k, v in OrganisationSerializer(tenant).data.items() if before.get(k) != v}
        audit.record(self.request, 'organisation_updated', obj=tenant, details={'changed': changed})


class UserViewSet(TenantScopedMixin, mixins.ListModelMixin, mixins.RetrieveModelMixin,
                  mixins.UpdateModelMixin, viewsets.GenericViewSet):
    """Admins manage users; DPOs can see them."""

    serializer_class = UserSerializer
    permission_classes = [IsTenantMember, AuditorReadOnly, role_required(ADMIN, read_roles=(ADMIN, DPO))]
    queryset = User.objects.all().order_by('email')
    http_method_names = ['get', 'patch', 'post', 'head', 'options']

    def get_queryset(self):
        return User.objects.filter(tenant_id=self.request.user.tenant_id).order_by('email')

    def paginate_queryset(self, queryset):
        return None  # an organisation's user list is small; return it whole

    def perform_update(self, serializer):
        before = {'role': serializer.instance.role, 'status': serializer.instance.status,
                  'name': serializer.instance.name}
        status_value = serializer.validated_data.get('status', serializer.instance.status)
        user = serializer.save(is_active=(status_value == 'active'))
        after = {'role': user.role, 'status': user.status, 'name': user.name}
        audit.record(self.request, 'user_updated', obj=user,
                     details={'changed': {k: [before[k], after[k]] for k in after if before[k] != after[k]}})

    @action(detail=True, methods=['post'])
    def deactivate(self, request, pk=None):
        user = self.get_object()
        if user.pk == request.user.pk:
            return _error('invalid', 'You cannot deactivate your own account.', status.HTTP_400_BAD_REQUEST)
        serializer = self.get_serializer(user, data={'status': 'inactive'}, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save(is_active=False)
        audit.record(request, 'user_deactivated', obj=user)
        return Response(UserSerializer(user).data)


class InviteViewSet(TenantScopedMixin, mixins.ListModelMixin, mixins.CreateModelMixin, viewsets.GenericViewSet):
    serializer_class = InviteSerializer
    permission_classes = [IsTenantMember, AuditorReadOnly, role_required(ADMIN)]
    queryset = Invite.objects.all()

    def paginate_queryset(self, queryset):
        return None

    def create(self, request, *args, **kwargs):
        serializer = InviteCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        invite, token = Invite.issue(
            tenant=request.user.tenant,
            email=serializer.validated_data['email'],
            role=serializer.validated_data['role'],
            invited_by=request.user,
        )
        services.send_invite(invite, token)
        audit.record(request, 'invite_created', obj=invite, details={'role': invite.role})
        return Response(InviteSerializer(invite).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=['post'])
    def revoke(self, request, pk=None):
        invite = self.get_object()
        if invite.accepted_at is None and invite.revoked_at is None:
            invite.revoked_at = timezone.now()
            invite.save(update_fields=['revoked_at', 'updated_at'])
            audit.record(request, 'invite_revoked', obj=invite)
        return Response(InviteSerializer(invite).data)


class AuditLogPagination(DefaultCursorPagination):
    ordering = '-at'


class AuditLogListView(generics.ListAPIView):
    """The organisation's audit log, newest first. Admins and DPOs only."""

    serializer_class = AuditLogSerializer
    permission_classes = [IsTenantMember, role_required(ADMIN, DPO)]
    pagination_class = AuditLogPagination

    def get_queryset(self):
        queryset = AuditLog.objects.for_tenant(self.request.user.tenant_id).select_related('actor')
        action_filter = self.request.query_params.get('action')
        if action_filter:
            queryset = queryset.filter(action=action_filter)
        return queryset

