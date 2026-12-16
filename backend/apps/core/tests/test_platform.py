"""Crypto, logging redaction, request IDs, health checks and the error format."""
import logging
from unittest import mock

from cryptography.fernet import Fernet
from django.test import SimpleTestCase, TestCase, override_settings
from rest_framework.test import APIClient

from apps.core import crypto, rls
from apps.core.logfilters import REDACTED, RedactSecretsFilter


class CryptoTests(SimpleTestCase):
    def tearDown(self):
        crypto.reset_key_cache()

    def test_round_trip_and_ciphertext_hides_value(self):
        token = crypto.encrypt_str('read-only-secret')
        self.assertNotIn('read-only-secret', token)
        self.assertEqual(crypto.decrypt_str(token), 'read-only-secret')
        self.assertEqual(crypto.encrypt_str(''), '')

    def test_key_rotation(self):
        old_key = Fernet.generate_key().decode()
        new_key = Fernet.generate_key().decode()
        with override_settings(FERNET_KEYS=[old_key]):
            crypto.reset_key_cache()
            token = crypto.encrypt_str('value')
        with override_settings(FERNET_KEYS=[new_key, old_key]):
            crypto.reset_key_cache()
            rotated = crypto.rotate_str(token)
        with override_settings(FERNET_KEYS=[new_key]):
            crypto.reset_key_cache()
            self.assertEqual(crypto.decrypt_str(rotated), 'value')
            with self.assertRaises(crypto.DecryptionError):
                crypto.decrypt_str(token)


class RedactionTests(SimpleTestCase):
    def test_secret_fields_are_redacted(self):
        record = logging.makeLogRecord({
            'msg': 'connector run %s',
            'args': ({'password': 'hunter2', 'region': 'pk', 'nested': {'api_key': 'abc'}},),
            'credential': 'AKIA-secret',
            'tenant_name': 'Indus',
        })
        RedactSecretsFilter().filter(record)
        self.assertEqual(record.credential, REDACTED)
        self.assertEqual(record.tenant_name, 'Indus')
        self.assertEqual(record.args[0]['password'], REDACTED)
        self.assertEqual(record.args[0]['nested']['api_key'], REDACTED)
        self.assertEqual(record.args[0]['region'], 'pk')
        self.assertNotIn('hunter2', record.getMessage())


class HealthAndErrorFormatTests(TestCase):
    def setUp(self):
        self.client = APIClient()

    def test_healthz_and_readyz(self):
        self.assertEqual(self.client.get('/healthz').json(), {'status': 'ok'})
        ready = self.client.get('/readyz')
        self.assertEqual(ready.status_code, 200)
        self.assertEqual(ready.json()['checks'], {'database': 'ok', 'cache': 'ok'})

    def test_every_response_has_a_request_id(self):
        response = self.client.get('/healthz')
        self.assertRegex(response['X-Request-ID'], r'^[a-f0-9]{32}$')
        response = self.client.get('/healthz', HTTP_X_REQUEST_ID='lb-1234abcd')
        self.assertEqual(response['X-Request-ID'], 'lb-1234abcd')
        response = self.client.get('/healthz', HTTP_X_REQUEST_ID='<script>')
        self.assertNotEqual(response['X-Request-ID'], '<script>')

    def test_unauthenticated_api_call_uses_error_format(self):
        response = self.client.get('/api/v1/status/')
        self.assertEqual(response.status_code, 401)
        body = response.json()
        self.assertEqual(set(body['error']), {'code', 'message', 'fields'})
        self.assertEqual(body['error']['code'], 'not_authenticated')

    def test_security_headers(self):
        response = self.client.get('/healthz')
        self.assertIn("default-src 'self'", response['Content-Security-Policy'])
        self.assertIn("frame-ancestors 'none'", response['Content-Security-Policy'])
        self.assertEqual(response['X-Content-Type-Options'], 'nosniff')
        self.assertEqual(response['X-Frame-Options'], 'DENY')


class RotateKeysCommandTests(TestCase):
    def tearDown(self):
        crypto.reset_key_cache()

    def test_command_re_encrypts_with_new_key(self):
        from io import StringIO

        from django.core.management import call_command

        from apps.core.testing import enable_mfa, make_member, make_minimal_tenant

        old_key, new_key = Fernet.generate_key().decode(), Fernet.generate_key().decode()
        with override_settings(FERNET_KEYS=[old_key]):
            crypto.reset_key_cache()
            user = make_member(make_minimal_tenant(), 'engineer')
            enable_mfa(user)
            secret = crypto.decrypt_str(user.mfa_secret_enc)
        with override_settings(FERNET_KEYS=[new_key, old_key]):
            crypto.reset_key_cache()
            call_command('rotate_fernet_keys', stdout=StringIO())
        with override_settings(FERNET_KEYS=[new_key]):
            crypto.reset_key_cache()
            user.refresh_from_db()
            self.assertEqual(crypto.decrypt_str(user.mfa_secret_enc), secret)


class DatabaseRoleCheckTests(TestCase):
    def test_no_warning_when_role_respects_rls(self):
        with mock.patch.object(rls, 'role_bypasses_rls', return_value=False):
            self.assertEqual(rls.check_database_role(), [])

    def test_warns_when_role_bypasses_rls(self):
        with mock.patch.object(rls, 'role_bypasses_rls', return_value=True):
            warnings = rls.check_database_role()
        self.assertEqual([w.id for w in warnings], ['pakcomply.W001'])

    def test_sqlite_never_reports_a_bypass(self):
        self.assertFalse(rls.role_bypasses_rls())
