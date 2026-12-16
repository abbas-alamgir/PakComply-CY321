"""Sign-in, MFA, lockout, sessions, password reset and invites (BUILD_SPEC 13.1)."""
import re
import time

import pyotp
import time_machine
from django.core import mail
from django.core.cache import cache
from django.test import TestCase
from rest_framework.test import APIClient

from apps.core.crypto import decrypt_str
from apps.core.testing import TEST_PASSWORD, enable_mfa, make_member, make_minimal_tenant
from apps.tenancy.models import AuditLog, Invite, User

STRONG_PASSWORD = 'Lahore-Rain-Mango-2026'


def register(client, org='Karachi Foods (Pvt) Ltd', email='owner@karachifoods.pk', name='Ayesha Khan'):
    return client.post('/api/v1/auth/register-org', {
        'organisation_name': org, 'name': name, 'email': email, 'password': STRONG_PASSWORD,
    }, format='json')


class RegistrationTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()

    def test_register_creates_organisation_and_admin_who_must_set_up_mfa(self):
        response = register(self.client)
        self.assertEqual(response.status_code, 201)
        user = response.json()['user']
        self.assertEqual(user['role'], 'admin')
        self.assertEqual(user['organisation']['name'], 'Karachi Foods (Pvt) Ltd')
        self.assertTrue(user['mfa_setup_required'])

        # Signed in, but blocked from the rest of the API until MFA is on.
        blocked = self.client.get('/api/v1/org')
        self.assertEqual(blocked.status_code, 403)
        self.assertEqual(blocked.json()['error']['code'], 'mfa_setup_required')
        self.assertEqual(self.client.get('/api/v1/auth/me').status_code, 200)

        self.assertTrue(AuditLog.all_objects.filter(action='organisation_registered').exists())

    def test_weak_password_is_rejected(self):
        response = self.client.post('/api/v1/auth/register-org', {
            'organisation_name': 'X', 'name': 'Y', 'email': 'y@x.pk', 'password': 'short',
        }, format='json')
        self.assertEqual(response.status_code, 400)
        self.assertIn('password', response.json()['error']['fields'])

    def test_email_already_in_use(self):
        register(self.client)
        response = register(APIClient(), org='Other', email='OWNER@karachifoods.pk')
        self.assertEqual(response.status_code, 400)
        self.assertIn('email', response.json()['error']['fields'])


class LoginTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()
        self.tenant = make_minimal_tenant()
        self.user = make_member(self.tenant, 'engineer', email='it@karachitech.pk')

    def login(self, password=TEST_PASSWORD, email='it@karachitech.pk', client=None):
        return (client or self.client).post('/api/v1/auth/login', {'email': email, 'password': password},
                                            format='json')

    def test_login_success_is_audited(self):
        response = self.login()
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.json()['mfa_required'])
        self.assertEqual(response.json()['user']['email'], 'it@karachitech.pk')
        self.assertTrue(AuditLog.objects.for_tenant(self.tenant).filter(
            action='login_succeeded', actor=self.user).exists())

    def test_email_is_case_insensitive(self):
        self.assertEqual(self.login(email='IT@KarachiTech.pk').status_code, 200)

    def test_failed_login_same_message_for_unknown_and_wrong_password(self):
        wrong = self.login(password='nope-nope-nope')
        unknown = self.login(email='nobody@example.pk')
        self.assertEqual(wrong.status_code, 400)
        self.assertEqual(wrong.json(), unknown.json())
        self.assertTrue(AuditLog.objects.for_tenant(self.tenant).filter(action='login_failed').exists())

    def test_lockout_after_five_failures(self):
        for _ in range(5):
            self.login(password='wrong-password-1')
        locked = self.login()  # even the right password is refused while locked
        self.assertEqual(locked.status_code, 429)
        self.assertEqual(locked.json()['error']['code'], 'locked')
        self.assertTrue(AuditLog.objects.for_tenant(self.tenant).filter(action='account_locked').exists())

        # After the 15-minute lock the address works again.
        with time_machine.travel(time.time() + 16 * 60):
            self.assertEqual(self.login().status_code, 200)

    def test_unknown_addresses_lock_the_same_way(self):
        for _ in range(5):
            self.login(email='ghost@example.pk', password='x' * 12)
        self.assertEqual(self.login(email='ghost@example.pk', password='x' * 12).status_code, 429)

    def test_inactive_user_cannot_sign_in(self):
        self.user.status = 'inactive'
        self.user.is_active = False
        self.user.save()
        self.assertEqual(self.login().status_code, 400)

    def test_login_requires_csrf_token(self):
        client = APIClient(enforce_csrf_checks=True)
        self.assertEqual(self.login(client=client).status_code, 403)
        client.get('/api/v1/auth/csrf')
        token = client.cookies['csrftoken'].value
        response = client.post('/api/v1/auth/login', {'email': 'it@karachitech.pk', 'password': TEST_PASSWORD},
                               format='json', HTTP_X_CSRFTOKEN=token)
        self.assertEqual(response.status_code, 200)

    def test_logout(self):
        self.login()
        self.assertEqual(self.client.post('/api/v1/auth/logout').status_code, 204)
        self.assertEqual(self.client.get('/api/v1/auth/me').status_code, 401)


class SessionTimeoutTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()
        self.user = make_member(make_minimal_tenant(), 'engineer', email='e@x.pk')

    def test_idle_session_expires_after_30_minutes(self):
        with time_machine.travel('2026-12-14 09:00:00+05:00', tick=False) as clock:
            self.client.post('/api/v1/auth/login', {'email': 'e@x.pk', 'password': TEST_PASSWORD}, format='json')
            clock.shift(29 * 60)
            self.assertEqual(self.client.get('/api/v1/auth/me').status_code, 200)
            clock.shift(31 * 60)
            self.assertEqual(self.client.get('/api/v1/auth/me').status_code, 401)

    def test_session_ends_after_12_hours_even_when_active(self):
        with time_machine.travel('2026-12-14 09:00:00+05:00', tick=False) as clock:
            self.client.post('/api/v1/auth/login', {'email': 'e@x.pk', 'password': TEST_PASSWORD}, format='json')
            for _ in range(25):  # a request every 29 minutes for just over 12 hours
                clock.shift(29 * 60)
                last = self.client.get('/api/v1/auth/me').status_code
            self.assertEqual(last, 401)


class MfaTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()
        register(self.client)
        self.user = User.objects.get(email='owner@karachifoods.pk')

    def _setup_mfa(self):
        setup = self.client.post('/api/v1/auth/mfa/setup')
        self.assertEqual(setup.status_code, 200)
        body = setup.json()
        self.assertTrue(body['qr_svg'].startswith('data:image/svg+xml'))
        secret = body['secret']
        confirm = self.client.post('/api/v1/auth/mfa/confirm', {'code': pyotp.TOTP(secret).now()}, format='json')
        self.assertEqual(confirm.status_code, 200)
        return secret, confirm.json()['recovery_codes']

    def test_setup_confirm_then_api_unlocked(self):
        secret, codes = self._setup_mfa()
        self.assertEqual(len(codes), 10)
        self.user.refresh_from_db()
        self.assertTrue(self.user.mfa_enabled)
        self.assertEqual(decrypt_str(self.user.mfa_secret_enc), secret)
        self.assertNotIn(secret, self.user.mfa_secret_enc)
        self.assertNotIn(codes[0], str(self.user.mfa_recovery_codes))  # only hashes stored
        self.assertEqual(self.client.get('/api/v1/org').status_code, 200)

    def test_wrong_confirm_code_keeps_mfa_off(self):
        self.client.post('/api/v1/auth/mfa/setup')
        response = self.client.post('/api/v1/auth/mfa/confirm', {'code': '000000'}, format='json')
        self.assertEqual(response.status_code, 400)
        self.user.refresh_from_db()
        self.assertFalse(self.user.mfa_enabled)

    def test_login_with_mfa_needs_a_code(self):
        secret, codes = self._setup_mfa()
        self.client.post('/api/v1/auth/logout')

        first = self.client.post('/api/v1/auth/login',
                                 {'email': 'owner@karachifoods.pk', 'password': STRONG_PASSWORD}, format='json')
        self.assertEqual(first.json(), {'mfa_required': True})
        self.assertEqual(self.client.get('/api/v1/auth/me').status_code, 401)  # not signed in yet

        bad = self.client.post('/api/v1/auth/mfa/verify', {'code': '123456'}, format='json')
        self.assertEqual(bad.status_code, 400)

        cache.clear()  # forget the setup code so the same window's code is not a replay
        good = self.client.post('/api/v1/auth/mfa/verify', {'code': pyotp.TOTP(secret).now()}, format='json')
        self.assertEqual(good.status_code, 200)
        self.assertEqual(self.client.get('/api/v1/org').status_code, 200)

    def test_totp_code_cannot_be_replayed(self):
        secret = enable_mfa(self.user)
        code = pyotp.TOTP(secret).now()
        self.client.post('/api/v1/auth/logout')
        for expected in (200, 400):
            client = APIClient()
            client.post('/api/v1/auth/login', {'email': 'owner@karachifoods.pk', 'password': STRONG_PASSWORD},
                        format='json')
            self.assertEqual(client.post('/api/v1/auth/mfa/verify', {'code': code}, format='json').status_code,
                             expected)

    def test_recovery_code_works_once(self):
        _, codes = self._setup_mfa()
        for expected in (200, 400):
            client = APIClient()
            client.post('/api/v1/auth/login', {'email': 'owner@karachifoods.pk', 'password': STRONG_PASSWORD},
                        format='json')
            response = client.post('/api/v1/auth/mfa/verify', {'recovery_code': codes[0]}, format='json')
            self.assertEqual(response.status_code, expected)

    def test_pending_mfa_expires_after_five_minutes(self):
        secret, _ = self._setup_mfa()
        client = APIClient()
        with time_machine.travel('2026-12-14 09:00:00+05:00', tick=False) as clock:
            client.post('/api/v1/auth/login', {'email': 'owner@karachifoods.pk', 'password': STRONG_PASSWORD},
                        format='json')
            clock.shift(6 * 60)
            response = client.post('/api/v1/auth/mfa/verify', {'code': pyotp.TOTP(secret).now()}, format='json')
        self.assertEqual(response.json()['error']['code'], 'mfa_expired')


class PasswordResetTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()
        self.user = make_member(make_minimal_tenant(), 'engineer', email='reset@x.pk')

    def _link(self):
        match = re.search(r'uid=([^&\s]+)&token=([^\s]+)', mail.outbox[-1].body)
        return match.group(1), match.group(2)

    def test_full_reset_flow_and_link_is_single_use(self):
        response = self.client.post('/api/v1/auth/password/reset', {'email': 'reset@x.pk'}, format='json')
        self.assertEqual(response.status_code, 200)
        uid, token = self._link()

        done = self.client.post('/api/v1/auth/password/reset/confirm',
                                {'uid': uid, 'token': token, 'password': STRONG_PASSWORD}, format='json')
        self.assertEqual(done.status_code, 200)
        again = self.client.post('/api/v1/auth/password/reset/confirm',
                                 {'uid': uid, 'token': token, 'password': 'Another-Strong-Pass-1'}, format='json')
        self.assertEqual(again.status_code, 400)

        login = self.client.post('/api/v1/auth/login', {'email': 'reset@x.pk', 'password': STRONG_PASSWORD},
                                 format='json')
        self.assertEqual(login.status_code, 200)

    def test_unknown_email_gets_the_same_answer_and_no_mail(self):
        known = self.client.post('/api/v1/auth/password/reset', {'email': 'reset@x.pk'}, format='json')
        sent = len(mail.outbox)
        unknown = self.client.post('/api/v1/auth/password/reset', {'email': 'nobody@x.pk'}, format='json')
        self.assertEqual(known.json(), unknown.json())
        self.assertEqual(len(mail.outbox), sent)

    def test_password_change_ends_other_sessions(self):
        other = APIClient()
        other.post('/api/v1/auth/login', {'email': 'reset@x.pk', 'password': TEST_PASSWORD}, format='json')
        self.assertEqual(other.get('/api/v1/auth/me').status_code, 200)
        self.client.post('/api/v1/auth/password/reset', {'email': 'reset@x.pk'}, format='json')
        uid, token = self._link()
        self.client.post('/api/v1/auth/password/reset/confirm',
                         {'uid': uid, 'token': token, 'password': STRONG_PASSWORD}, format='json')
        self.assertEqual(other.get('/api/v1/auth/me').status_code, 401)


class InviteTests(TestCase):
    def setUp(self):
        cache.clear()
        self.tenant = make_minimal_tenant()
        self.admin = make_member(self.tenant, 'admin', email='admin@x.pk')
        self.client = APIClient()
        self.client.force_login(self.admin)

    def _token(self):
        return re.search(r'token=([^\s]+)', mail.outbox[-1].body).group(1)

    def test_invite_and_accept(self):
        response = self.client.post('/api/v1/invites', {'email': 'New.Hire@X.pk', 'role': 'dpo'}, format='json')
        self.assertEqual(response.status_code, 201)
        self.assertNotIn('token', response.json())
        token = self._token()

        invitee = APIClient()
        accepted = invitee.post('/api/v1/auth/invite/accept',
                                {'token': token, 'name': 'Bilal Ahmed', 'password': STRONG_PASSWORD}, format='json')
        self.assertEqual(accepted.status_code, 201)
        user = User.objects.get(email='new.hire@x.pk')
        self.assertEqual((user.tenant_id, user.role), (self.tenant.pk, 'dpo'))
        self.assertTrue(accepted.json()['user']['mfa_setup_required'])

        reused = APIClient().post('/api/v1/auth/invite/accept',
                                  {'token': token, 'name': 'X', 'password': STRONG_PASSWORD}, format='json')
        self.assertEqual(reused.status_code, 400)

    def test_revoked_and_expired_invites_fail(self):
        self.client.post('/api/v1/invites', {'email': 'a@x.pk', 'role': 'employee'}, format='json')
        token = self._token()
        invite = Invite.objects.get(email='a@x.pk')
        self.client.post(f'/api/v1/invites/{invite.pk}/revoke')
        response = APIClient().post('/api/v1/auth/invite/accept',
                                    {'token': token, 'name': 'A', 'password': STRONG_PASSWORD}, format='json')
        self.assertEqual(response.status_code, 400)

        self.client.post('/api/v1/invites', {'email': 'b@x.pk', 'role': 'employee'}, format='json')
        token = self._token()
        with time_machine.travel(time.time() + 8 * 24 * 3600):
            response = APIClient().post('/api/v1/auth/invite/accept',
                                        {'token': token, 'name': 'B', 'password': STRONG_PASSWORD}, format='json')
        self.assertEqual(response.status_code, 400)

    def test_only_token_hash_is_stored(self):
        self.client.post('/api/v1/invites', {'email': 'c@x.pk', 'role': 'employee'}, format='json')
        token = self._token()
        self.assertFalse(Invite.objects.filter(token_hash=token).exists())
