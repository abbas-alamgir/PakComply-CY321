"""
Phase 8: auditor grants, trust page, tenant export and deletion, AI rewording.

Done when:
* an expired grant blocks the auditor;
* the trust page shows only the published controls and no evidence files;
* an export contains every tenant table.
"""
import io
import json
import zipfile
from datetime import timedelta
from unittest import mock

from django.test import override_settings
from django.utils import timezone

from apps.compliance import rewording
from apps.compliance.models import Assessment, Control, Recommendation
from apps.compliance.tests.test_phase1_api import client_for
from apps.compliance.tests.test_phase2_api import Phase2Base, member
from apps.core.testing import grant_auditor, make_member, make_minimal_tenant
from apps.evidence.models import Evidence
from apps.portal import services
from apps.portal.models import AuditorGrant, TenantDeletion
from apps.tenancy.models import AuditLog, Tenant, User


def bare_auditor(tenant):
    """An auditor without the grant make_member adds."""
    user = member(tenant, 'auditor')
    AuditorGrant.all_objects.filter(user=user).delete()
    return user


class GrantTests(Phase2Base):
    def grant(self, client=None, **body):
        body = {'scope': ['all'], 'expires_at': (timezone.now() + timedelta(days=7)).isoformat(), **body}
        return (client or self.api).post('/api/v1/auditor-grants', body, format='json')

    def test_expired_grant_blocks_the_auditor(self):
        aid = self.start()
        auditor = bare_auditor(self.tenant)
        api = client_for(auditor)
        resp = api.get('/api/v1/assessments')
        self.assertEqual(resp.status_code, 403)
        self.assertEqual(resp.json()['error']['code'], 'auditor_grant_inactive')

        grant = grant_auditor(auditor)
        self.assertEqual(api.get(f'/api/v1/assessments/{aid}').status_code, 200)
        grant.expires_at = timezone.now() - timedelta(seconds=1)
        grant.save()
        self.assertEqual(api.get(f'/api/v1/assessments/{aid}').status_code, 403)
        self.assertEqual(api.get('/api/v1/dashboard').status_code, 403)

    def test_revoked_and_future_grants_block(self):
        auditor = bare_auditor(self.tenant)
        api = client_for(auditor)
        grant_auditor(auditor, starts_at=timezone.now() + timedelta(days=1))
        self.assertEqual(api.get('/api/v1/assessments').status_code, 403)
        g = self.grant(user=str(auditor.pk)).json()
        self.assertEqual(api.get('/api/v1/assessments').status_code, 200)
        self.assertEqual(self.api.delete(f'/api/v1/auditor-grants/{g["id"]}').status_code, 204)
        self.assertEqual(api.get('/api/v1/assessments').status_code, 403)
        self.assertEqual(AuditorGrant.objects.get(pk=g['id']).state, 'revoked')
        self.assertTrue(AuditLog.objects.filter(action='auditor_grant_revoked').exists())

    def test_scoped_grant_shows_only_granted_assessments(self):
        first = self.start()
        a = Assessment.objects.get(pk=first)
        Assessment.objects.filter(pk=first).update(status='completed')
        second = str(Assessment.objects.create(tenant=self.tenant, framework=a.framework, created_by=self.admin).pk)
        auditor = bare_auditor(self.tenant)
        grant_auditor(auditor, scope=[first])
        api = client_for(auditor)
        data = api.get('/api/v1/assessments').json()
        rows = data['results'] if isinstance(data, dict) else data
        self.assertEqual([r['id'] for r in rows], [first])
        self.assertEqual(client_for(self.admin).get('/api/v1/assessments').status_code, 200)
        self.assertEqual(api.get(f'/api/v1/assessments/{second}').status_code, 404)
        self.assertEqual(api.get(f'/api/v1/assessments/{second}/findings').status_code, 404)

    def test_auditor_still_cannot_write_with_a_grant(self):
        api = client_for(member(self.tenant, 'auditor'))
        self.assertEqual(api.post('/api/v1/assessments').status_code, 403)

    def test_role_matrix_for_grants(self):
        auditor = bare_auditor(self.tenant)
        self.assertEqual(self.grant(user=str(auditor.pk)).status_code, 201)
        for role, read, write in (('dpo', 200, 403), ('engineer', 403, 403), ('employee', 403, 403),
                                  ('auditor', 403, 403)):
            api = client_for(member(self.tenant, role))
            self.assertEqual(api.get('/api/v1/auditor-grants').status_code, read, role)
            self.assertEqual(self.grant(api, user=str(auditor.pk)).status_code, write, role)

    def test_grant_validation(self):
        auditor = bare_auditor(self.tenant)
        engineer = member(self.tenant, 'engineer')
        other = bare_auditor(make_minimal_tenant(name='Other Org'))
        now = timezone.now()
        self.assertEqual(self.grant(user=str(engineer.pk)).status_code, 400)
        self.assertEqual(self.grant(user=str(other.pk)).status_code, 400)
        self.assertEqual(self.grant(user=str(auditor.pk), expires_at=(now - timedelta(days=1)).isoformat())
                         .status_code, 400)
        self.assertEqual(self.grant(user=str(auditor.pk), expires_at=(now + timedelta(days=400)).isoformat())
                         .status_code, 400)
        self.assertEqual(self.grant(user=str(auditor.pk), scope=['not-a-uuid']).status_code, 400)
        resp = self.grant(user=str(auditor.pk))
        self.assertEqual(resp.json()['state'], 'active')
        self.assertTrue(AuditLog.objects.filter(action='auditor_grant_created').exists())

    def test_grants_of_another_tenant_are_404(self):
        other_admin = make_member(make_minimal_tenant(name='Other Org'), 'admin')
        g = grant_auditor(bare_auditor(self.tenant))
        self.assertEqual(client_for(other_admin).delete(f'/api/v1/auditor-grants/{g.pk}').status_code, 404)


class TrustPageTests(Phase2Base):
    def setUp(self):
        super().setUp()
        controls = list(Control.objects.filter(tenant__isnull=True, requirements__isnull=False).distinct()
                        .order_by('code')[:3])
        self.assertEqual(len(controls), 3)
        self.published, self.hidden = controls[:2], controls[2]

    def put(self, client=None, **body):
        body = {'enabled': True, 'slug': 'indus-logistics', 'headline': 'How we protect your data',
                'contact_email': 'privacy@indus.pk', 'published_controls': [c.code for c in self.published], **body}
        return (client or self.api).put('/api/v1/trust-page', body, format='json')

    def test_public_page_shows_only_published_controls_and_no_evidence(self):
        aid = self.start()
        self.upload(control=str(self.published[0].pk), title='Board minutes', assessment=aid)
        self.evaluate(aid)
        self.assertEqual(self.put().status_code, 200)
        public = client_for(self.admin)
        public.logout()
        resp = public.get('/api/v1/public/trust/indus-logistics')
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual([c['code'] for c in data['controls']], sorted(c.code for c in self.published))
        self.assertNotIn(self.hidden.code, json.dumps(data))
        text = json.dumps(data).lower()
        for forbidden in ('evidence', 'proof.pdf', 'board minutes', 'file', 'hash', self.admin.email):
            self.assertNotIn(forbidden, text)
        self.assertTrue(all(c['status'] in {'met', 'in_progress', 'pending_commission', 'not_applicable',
                                            'not_assessed'} for c in data['controls']))

    def test_disabled_or_unknown_page_is_404(self):
        self.put(enabled=False)
        self.assertEqual(self.client.get('/api/v1/public/trust/indus-logistics').status_code, 404)
        self.assertEqual(self.client.get('/api/v1/public/trust/nope').status_code, 404)

    def test_role_matrix_and_slug_rules(self):
        self.assertEqual(self.put().status_code, 200)
        self.assertEqual(self.api.get('/api/v1/trust-page').json()['public_url'], '/trust/indus-logistics')
        for role, read in (('dpo', 200), ('engineer', 403), ('employee', 403), ('auditor', 403)):
            api = client_for(member(self.tenant, role))
            self.assertEqual(api.get('/api/v1/trust-page').status_code, read, role)
            self.assertEqual(self.put(api).status_code, 403, role)
        other = make_member(make_minimal_tenant(name='Other Org'), 'admin')
        self.assertEqual(self.put(client_for(other)).status_code, 400)  # slug taken
        self.assertEqual(self.put(slug='Bad Slug!').status_code, 400)
        self.assertEqual(self.put(published_controls=['C-NOPE']).status_code, 400)


class ExportTests(Phase2Base):
    def test_export_contains_every_tenant_table_without_secrets(self):
        aid = self.start()
        self.evaluate(aid)
        self.upload(title='=HYPERLINK("http://evil")')
        resp = self.api.get('/api/v1/org/export')
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp['Content-Type'], 'application/zip')
        zf = zipfile.ZipFile(io.BytesIO(resp.content))
        names = set(zf.namelist())
        from django.apps import apps
        expected = {m._meta.db_table for m in apps.get_models()
                    if not m._meta.proxy and m._meta.managed and any(
                        f.name == 'tenant' and f.is_relation for f in m._meta.concrete_fields)}
        self.assertIn('tenancy_user', expected)
        for table in expected | {'tenancy_tenant'}:
            self.assertIn(f'json/{table}.json', names, table)
            if table != 'tenancy_tenant':
                self.assertIn(f'csv/{table}.csv', names, table)
        users = json.loads(zf.read('json/tenancy_user.json'))
        self.assertTrue(any(u['email'] == self.admin.email for u in users))
        blob = b''.join(zf.read(n) for n in names).decode('utf-8', 'replace')
        for secret in ('pbkdf2_', 'mfa_secret_enc', 'credential_enc', 'agent_token_hash', '"password"'):
            self.assertNotIn(secret, blob)
        self.assertIn("'=HYPERLINK", zf.read('csv/evidence_evidence.csv').decode())
        self.assertTrue(AuditLog.objects.filter(action='tenant_exported').exists())

    def test_only_admins_can_export(self):
        for role in ('dpo', 'engineer', 'employee', 'auditor'):
            self.assertEqual(client_for(member(self.tenant, role)).get('/api/v1/org/export').status_code, 403, role)

    def test_export_holds_only_this_tenant(self):
        other = make_minimal_tenant(name='Other Org')
        make_member(other, 'engineer', email='spy@other.pk')
        zf = zipfile.ZipFile(io.BytesIO(self.api.get('/api/v1/org/export').content))
        self.assertNotIn(b'spy@other.pk', zf.read('json/tenancy_user.json'))


class DeletionTests(Phase2Base):
    def test_schedule_cancel_and_roles(self):
        self.assertEqual(self.api.post('/api/v1/org/deletion', {'confirm_name': 'wrong'}).status_code, 400)
        resp = self.api.post('/api/v1/org/deletion', {'confirm_name': 'Indus Logistics'})
        self.assertEqual(resp.status_code, 202)
        self.assertTrue(self.api.get('/api/v1/org/deletion').json()['scheduled'])
        self.assertEqual(client_for(member(self.tenant, 'dpo')).delete('/api/v1/org/deletion').status_code, 403)
        self.assertEqual(self.api.delete('/api/v1/org/deletion').status_code, 204)
        self.assertFalse(self.api.get('/api/v1/org/deletion').json()['scheduled'])
        self.assertEqual(self.api.delete('/api/v1/org/deletion').status_code, 404)
        actions = set(AuditLog.objects.values_list('action', flat=True))
        self.assertTrue({'tenant_deletion_scheduled', 'tenant_deletion_cancelled'} <= actions)

    def test_purge_waits_30_days_then_deletes_everything(self):
        aid = self.start()
        self.evaluate(aid)
        self.api.post('/api/v1/org/deletion', {'confirm_name': 'Indus Logistics'})
        self.assertEqual(services.purge_due(), {})
        later = timezone.now() + timedelta(days=31)
        self.assertEqual(services.purge_due(later), {str(self.tenant.pk): 'deleted'})
        self.assertFalse(Tenant.objects.filter(pk=self.tenant.pk).exists())
        self.assertFalse(User.objects.filter(email=self.admin.email).exists())
        self.assertTrue(AuditLog.objects.filter(action='tenant_purged', object_id=str(self.tenant.pk)).exists())

    def test_retained_evidence_is_kept_until_retention_ends(self):
        aid = self.start()
        self.evaluate(aid)
        self.assertEqual(self.upload(title='Retained').status_code, 201)
        ev = Evidence.objects.get(title='Retained')
        self.api.post('/api/v1/org/deletion', {'confirm_name': 'Indus Logistics'})
        later = timezone.now() + timedelta(days=31)
        self.assertGreater(ev.retention_until, later)
        self.assertEqual(services.purge_due(later), {str(self.tenant.pk): 'retained'})
        self.assertTrue(Evidence.all_objects.filter(pk=ev.pk).exists())
        self.assertFalse(Recommendation.all_objects.filter(tenant=self.tenant).exists())
        admin = User.objects.get(pk=self.admin.pk)
        self.assertFalse(admin.is_active)
        self.assertTrue(admin.email.endswith('@deleted.invalid'))
        self.assertTrue(TenantDeletion.all_objects.get(tenant=self.tenant).purged_at)
        self.assertEqual(services.purge_due(ev.retention_until + timedelta(days=1)),
                         {str(self.tenant.pk): 'deleted'})
        self.assertFalse(Tenant.objects.filter(pk=self.tenant.pk).exists())


class RewordingTests(Phase2Base):
    def test_safety_check(self):
        text = 'Encrypt laptops. A fine of up to PKR 25 million applies.'
        self.assertTrue(rewording.is_safe(text, 's.9(2)', 'Turn on encryption (s.9(2)); fines reach PKR 25 million.'))
        self.assertFalse(rewording.is_safe(text, 's.9(2)', 'Turn on encryption; fines reach PKR 25 million.'))
        self.assertFalse(rewording.is_safe(text, 's.9(2)', 'Encrypt (s.9(2)); fines reach PKR 50 million.'))
        self.assertFalse(rewording.is_safe(text, 's.9(2)', 'Encrypt (s.9(2)).'))
        self.assertFalse(rewording.is_safe(text, 's.9(2)', 'Encrypt (s.9(2), s.13); PKR 25 million.'))

    def evaluate_with(self, reply):
        aid = self.start()
        self.answer(aid, 'Q-SEC-05', 'no')
        with override_settings(LLM_PROVIDER='anthropic'), \
                mock.patch.object(rewording, 'call_llm', side_effect=reply) as llm:
            self.evaluate(aid)
        return Recommendation.objects.filter(finding__assessment_id=aid), llm

    def test_off_by_default(self):
        recs, llm = self.evaluate_with(lambda p: 'x')
        llm.assert_not_called()
        self.assertTrue(recs.exists())

    def test_on_rewrites_but_keeps_reference_or_falls_back(self):
        self.tenant.settings_json = {'ai_rewording': True}
        self.tenant.save()

        def reply(prompt):
            ref = prompt.split('legal reference "', 1)[1].split('"', 1)[0]
            return f'Tailored for you ({ref}).' if 's.9' in ref else 'Dropped the reference.'
        recs, llm = self.evaluate_with(reply)
        self.assertTrue(llm.called)
        for rec in recs:
            if rec.bill_reference.startswith('s.9'):
                self.assertTrue(rec.text.startswith('Tailored for you'), rec.text)
            else:
                self.assertNotIn('Dropped', rec.text)

    def test_api_failure_keeps_template(self):
        self.tenant.settings_json = {'ai_rewording': True}
        self.tenant.save()
        recs, _ = self.evaluate_with(RuntimeError('quota'))
        self.assertTrue(recs.exists())

    def test_org_setting_toggle(self):
        resp = self.api.patch('/api/v1/org', {'ai_rewording': True}, format='json')
        self.assertEqual(resp.status_code, 200, resp.content)
        self.assertTrue(resp.json()['ai_rewording'])
        self.tenant.refresh_from_db()
        self.assertTrue(self.tenant.settings_json['ai_rewording'])
        self.assertIn('ai_available', resp.json())
