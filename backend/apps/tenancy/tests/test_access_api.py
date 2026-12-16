"""
Phase 0 "Done when" checks: two organisations each see only their own data,
cross-tenant IDs return 404, the role matrix holds (BUILD_SPEC 12.3) and an
auditor gets 403 on every write.
"""
from django.core.cache import cache
from django.test import TestCase
from rest_framework.test import APIClient

from apps.core.testing import make_member, make_minimal_tenant
from apps.tenancy.models import AuditLog, Invite


class TenantIsolationTests(TestCase):
    def setUp(self):
        cache.clear()
        self.tenant_a = make_minimal_tenant(name='Alpha Traders')
        self.tenant_b = make_minimal_tenant(name='Beta Clinics')
        self.admin_a = make_member(self.tenant_a, 'admin', email='admin@alpha.pk')
        self.admin_b = make_member(self.tenant_b, 'admin', email='admin@beta.pk')
        self.staff_b = make_member(self.tenant_b, 'employee', email='staff@beta.pk')
        self.client_a = APIClient()
        self.client_a.force_login(self.admin_a)
        self.client_b = APIClient()
        self.client_b.force_login(self.admin_b)

    def test_each_organisation_sees_only_its_own_users(self):
        emails_a = {u['email'] for u in self.client_a.get('/api/v1/users').json()}
        emails_b = {u['email'] for u in self.client_b.get('/api/v1/users').json()}
        self.assertEqual(emails_a, {'admin@alpha.pk'})
        self.assertEqual(emails_b, {'admin@beta.pk', 'staff@beta.pk'})

    def test_other_tenants_ids_return_404_for_read_and_write(self):
        url = f'/api/v1/users/{self.staff_b.pk}'
        self.assertEqual(self.client_a.get(url).status_code, 404)
        self.assertEqual(self.client_a.patch(url, {'role': 'admin'}, format='json').status_code, 404)
        self.assertEqual(self.client_a.post(f'{url}/deactivate').status_code, 404)
        self.staff_b.refresh_from_db()
        self.assertEqual((self.staff_b.role, self.staff_b.status), ('employee', 'active'))

    def test_invites_are_isolated(self):
        self.client_b.post('/api/v1/invites', {'email': 'new@beta.pk', 'role': 'employee'}, format='json')
        invite_b = Invite.objects.get(email='new@beta.pk')
        self.assertEqual(self.client_a.get('/api/v1/invites').json(), [])
        self.assertEqual(self.client_a.post(f'/api/v1/invites/{invite_b.pk}/revoke').status_code, 404)

    def test_audit_log_is_isolated(self):
        self.client_b.patch('/api/v1/org', {'sector': 'Healthcare'}, format='json')
        entries_a = self.client_a.get('/api/v1/audit-log').json()['results']
        self.assertFalse(any(e['action'] == 'organisation_updated' for e in entries_a))
        entries_b = self.client_b.get('/api/v1/audit-log').json()['results']
        self.assertTrue(any(e['action'] == 'organisation_updated' for e in entries_b))

    def test_org_endpoint_returns_own_organisation(self):
        self.assertEqual(self.client_a.get('/api/v1/org').json()['name'], 'Alpha Traders')
        self.assertEqual(self.client_b.get('/api/v1/org').json()['name'], 'Beta Clinics')


class RoleMatrixTests(TestCase):
    """Positive and negative cases for every Phase 0 endpoint (AGENTS.md rule 1)."""

    ROLES = ('admin', 'dpo', 'engineer', 'employee', 'auditor')

    def setUp(self):
        cache.clear()
        self.tenant = make_minimal_tenant(name='Gamma Bank')
        self.users = {role: make_member(self.tenant, role) for role in self.ROLES}
        self.target = make_member(self.tenant, 'employee', email='target@gamma.pk')

    def client_for(self, role):
        client = APIClient()
        client.force_login(self.users[role])
        return client

    def assert_matrix(self, method, url, allowed, data=None):
        for role in self.ROLES:
            with self.subTest(role=role, method=method, url=url):
                response = getattr(self.client_for(role), method)(url, data or {}, format='json')
                if role in allowed:
                    self.assertLess(response.status_code, 400, response.content)
                else:
                    self.assertEqual(response.status_code, 403, response.content)

    def test_read_org_everyone(self):
        self.assert_matrix('get', '/api/v1/org', allowed=self.ROLES)

    def test_update_org_admin_only(self):
        self.assert_matrix('patch', '/api/v1/org', allowed=('admin',), data={'sector': 'Banking'})

    def test_list_users_admin_and_dpo(self):
        self.assert_matrix('get', '/api/v1/users', allowed=('admin', 'dpo'))

    def test_update_user_admin_only(self):
        self.assert_matrix('patch', f'/api/v1/users/{self.target.pk}', allowed=('admin',), data={'name': 'T'})

    def test_invite_admin_only(self):
        for role in self.ROLES:
            with self.subTest(role=role):
                response = self.client_for(role).post(
                    '/api/v1/invites', {'email': f'{role}-invitee@gamma.pk', 'role': 'employee'}, format='json')
                self.assertEqual(response.status_code, 201 if role == 'admin' else 403)

    def test_audit_log_admin_and_dpo(self):
        self.assert_matrix('get', '/api/v1/audit-log', allowed=('admin', 'dpo'))

    def test_status_endpoint_every_member(self):
        self.assert_matrix('get', '/api/v1/status/', allowed=self.ROLES)

    def test_auditor_gets_403_on_every_write(self):
        auditor = self.client_for('auditor')
        writes = [
            ('patch', '/api/v1/org', {'sector': 'x'}),
            ('patch', f'/api/v1/users/{self.target.pk}', {'role': 'admin'}),
            ('post', f'/api/v1/users/{self.target.pk}/deactivate', {}),
            ('post', '/api/v1/invites', {'email': 'z@gamma.pk', 'role': 'admin'}),
        ]
        for method, url, data in writes:
            with self.subTest(method=method, url=url):
                response = getattr(auditor, method)(url, data, format='json')
                self.assertEqual(response.status_code, 403)
        self.assertTrue(AuditLog.objects.for_tenant(self.tenant).filter(
            action='permission_denied', actor=self.users['auditor']).exists())

    def test_admin_or_dpo_without_mfa_is_blocked(self):
        for role in ('admin', 'dpo'):
            user = self.users[role]
            user.mfa_enabled = False
            user.save()
            client = APIClient()
            client.force_login(user)
            response = client.get('/api/v1/org')
            self.assertEqual(response.status_code, 403)
            self.assertEqual(response.json()['error']['code'], 'mfa_setup_required')

    def test_last_admin_cannot_be_demoted_or_deactivated(self):
        admin = self.client_for('admin')
        response = admin.patch(f"/api/v1/users/{self.users['admin'].pk}", {'role': 'dpo'}, format='json')
        self.assertEqual(response.status_code, 400)
        response = admin.post(f"/api/v1/users/{self.users['admin'].pk}/deactivate")
        self.assertEqual(response.status_code, 400)

    def test_deactivated_user_loses_access(self):
        admin = self.client_for('admin')
        staff = APIClient()
        staff.force_login(self.target)
        self.assertEqual(staff.get('/api/v1/org').status_code, 200)
        admin.post(f'/api/v1/users/{self.target.pk}/deactivate')
        # The session is no longer valid at all: the user is signed out.
        self.assertEqual(staff.get('/api/v1/org').status_code, 401)

    def test_user_changes_are_audited(self):
        self.client_for('admin').patch(f'/api/v1/users/{self.target.pk}', {'role': 'engineer'}, format='json')
        entry = AuditLog.objects.for_tenant(self.tenant).get(action='user_updated')
        self.assertEqual(entry.details['changed']['role'], ['employee', 'engineer'])

    def test_superuser_without_tenant_cannot_use_tenant_api(self):
        from apps.tenancy.models import User

        root = User.objects.create_superuser(username='root', email='root@platform.pk', password='x' * 16)
        client = APIClient()
        client.force_login(root)
        self.assertEqual(client.get('/api/v1/users').status_code, 403)
