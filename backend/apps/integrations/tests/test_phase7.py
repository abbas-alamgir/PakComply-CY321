"""
Phase 7: identity and cloud connectors, the scheduler, Run now, health and retries.

"Done when" (BUILD_SPEC 15, Phase 7):
* with mocked API responses (moto for AWS, recorded JSON for Google and
  Microsoft) the tests produce the correct results;
* a status change from pass to fail creates a Task and an Alert;
* credentials never appear in API responses or logs.
"""
import json
import uuid
from datetime import timedelta
from pathlib import Path
from unittest import mock
from urllib.parse import parse_qs

import boto3
import httpx
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from django.utils import timezone
from moto import mock_aws

from apps.compliance.models import Task, TestResult
from apps.compliance.tests.test_phase1_api import Phase1Base, client_for
from apps.compliance.tests.test_phase2_api import member
from apps.core.testing import make_minimal_tenant
from apps.integrations import sync, tasks
from apps.integrations.connectors import (
    AwsConnector,
    ConnectorError,
    GoogleWorkspaceConnector,
    Microsoft365Connector,
    TransientConnectorError,
)
from apps.integrations.models import ConnectorRun, Integration
from apps.inventory.models import DataStore, Resource
from apps.privacy_ops.models import Alert

FIXTURES = Path(__file__).parent / 'fixtures'
RECENT = (timezone.now() - timedelta(days=2)).strftime('%Y-%m-%dT%H:%M:%S.000Z')
SECRET = 'm365-client-secret-value-do-not-leak'  # nosec B105 - a fake test value


def fixture(name: str, **patch) -> dict:
    data = json.loads((FIXTURES / name).read_text(encoding='utf-8').replace('{{RECENT}}', RECENT))
    for user in data.get('users', data.get('value', [])):
        key = user.get('id')
        if key in patch:
            user.update(patch[key])
    return data


def pem_key() -> str:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    return key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                             serialization.NoEncryption()).decode()


def google_transport(seen: list | None = None, **patch):
    def handler(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(request)
        if request.url.host == 'oauth2.googleapis.com':
            form = parse_qs(request.content.decode())
            assert form['grant_type'] == ['urn:ietf:params:oauth:grant-type:jwt-bearer']
            assert form['assertion'][0].count('.') == 2
            return httpx.Response(200, json={'access_token': 'google-token', 'expires_in': 3600})
        assert request.headers['Authorization'] == 'Bearer google-token'
        assert request.url.params['customer'] == 'my_customer'
        page = 'google_users_page2.json' if request.url.params.get('pageToken') == 'page-2' \
            else 'google_users_page1.json'
        return httpx.Response(200, json=fixture(page, **patch))
    return httpx.MockTransport(handler)


def m365_transport(status_code: int = 200, **patch):
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == 'login.microsoftonline.com':
            assert request.url.path == '/contoso-tenant-id/oauth2/v2.0/token'
            if status_code != 200:
                return httpx.Response(status_code, json={'error': 'invalid_client', 'error_description': SECRET})
            return httpx.Response(200, json={'access_token': 'graph-token'})
        assert request.headers['Authorization'] == 'Bearer graph-token'
        if 'userRegistrationDetails' in request.url.path:
            return httpx.Response(200, json=fixture('m365_registration.json', **patch))
        if '$skiptoken=page2' in str(request.url) or 'skiptoken' in request.url.params:
            return httpx.Response(200, json=fixture('m365_users_page2.json'))
        return httpx.Response(200, json=fixture('m365_users.json', **patch))
    return httpx.MockTransport(handler)


class ConnectorBase(Phase1Base):
    def setUp(self):
        super().setUp()
        self.engineer = member(self.tenant, 'engineer')
        self.eng_api = client_for(self.engineer)

    def google(self, **fields):
        fields = {'status': 'pending', 'config_json': {'admin_email': 'ayesha@demo-fintech.pk'}, **fields}
        i = Integration.objects.create(tenant=self.tenant, type='google_workspace', **fields)
        i.set_credential(json.dumps({'type': 'service_account', 'client_email': 'svc@demo.iam.gserviceaccount.com',
                                     'private_key': pem_key()}))
        i.save()
        return i

    def m365(self):
        i = Integration.objects.create(tenant=self.tenant, type='microsoft365', status='pending')
        i.set_credential(json.dumps({'tenant_id': 'contoso-tenant-id', 'client_id': 'app-id',
                                     'client_secret': SECRET}))
        i.save()
        return i

    def latest(self, code, external_id):
        return (TestResult.objects.for_tenant(self.tenant).filter(test__code=code, resource_id=external_id)
                .order_by('-evaluated_at').first())


class GoogleWorkspaceTests(ConnectorBase):
    def test_recorded_directory_gives_the_right_results(self):
        integration = self.google()
        seen = []
        row = sync.run(integration, connector=GoogleWorkspaceConnector(integration, transport=google_transport(seen)))
        self.assertEqual(row.status, 'success', row.error)
        self.assertEqual(row.summary_json['resources'], 4)
        self.assertEqual(len([r for r in seen if r.url.host == 'admin.googleapis.com']), 2)  # followed the page
        self.assertEqual(self.latest('T-IDP-MFA-ALL', 'google:1001').status, 'pass')
        self.assertEqual(self.latest('T-IDP-MFA-ALL', 'google:1002').status, 'fail')
        self.assertEqual(self.latest('T-IDP-MFA-ALL', 'google:1004').status, 'not_applicable')  # suspended
        self.assertEqual(self.latest('T-IDP-ADMIN-MFA', 'google:1001').status, 'pass')
        self.assertEqual(self.latest('T-IDP-ADMIN-MFA', 'google:1002').status, 'not_applicable')
        self.assertEqual(self.latest('T-IDP-INACTIVE-90', 'google:1003').status, 'fail')  # never signed in, old
        self.assertEqual(self.latest('T-IDP-INACTIVE-90', 'google:1001').status, 'pass')
        self.assertEqual(self.latest('T-IDP-ADMIN-COUNT', 'google:1001').status, 'pass')
        integration.refresh_from_db()
        self.assertEqual((integration.status, integration.health), ('active', 'ok'))
        self.assertTrue(Task.objects.for_tenant(self.tenant).filter(source_id='T-IDP-MFA-ALL:google:1002').exists())

    def test_admin_count_over_the_configured_limit_fails(self):
        integration = self.google()
        integration.config_json['max_admins'] = 1
        integration.save()
        transport = google_transport(**{'1002': {'isAdmin': True, 'isEnrolledIn2Sv': True}})
        sync.run(integration, connector=GoogleWorkspaceConnector(integration, transport=transport))
        result = self.latest('T-IDP-ADMIN-COUNT', 'google:1001')
        self.assertEqual(result.status, 'fail')
        self.assertEqual(result.detail_json['admin_count'], 2)

    def test_the_assertion_is_signed_for_the_read_only_scope(self):
        import base64

        from apps.integrations.connectors.google_workspace import SCOPE, signed_assertion

        token = signed_assertion('svc@x.iam.gserviceaccount.com', pem_key(), 'admin@x.pk', now=1_700_000_000)
        claims = json.loads(base64.urlsafe_b64decode(token.split('.')[1] + '=='))
        self.assertEqual(claims['scope'], 'https://www.googleapis.com/auth/admin.directory.user.readonly')
        self.assertEqual((claims['sub'], claims['exp'] - claims['iat']), ('admin@x.pk', 3600))
        self.assertEqual(SCOPE, claims['scope'])


class Microsoft365Tests(ConnectorBase):
    def test_recorded_graph_responses_give_the_right_results(self):
        integration = self.m365()
        row = sync.run(integration, connector=Microsoft365Connector(integration, transport=m365_transport()))
        self.assertEqual(row.status, 'success', row.error)
        self.assertEqual(row.summary_json['resources'], 3)
        self.assertEqual(self.latest('T-IDP-ADMIN-MFA', 'm365:aaaa-1').status, 'pass')
        self.assertEqual(self.latest('T-IDP-MFA-ALL', 'm365:aaaa-2').status, 'fail')
        self.assertEqual(self.latest('T-IDP-INACTIVE-90', 'm365:aaaa-2').status, 'fail')
        self.assertEqual(self.latest('T-IDP-MFA-ALL', 'm365:aaaa-3').status, 'not_applicable')

    def test_user_missing_from_the_registration_report_needs_evidence(self):
        integration = self.m365()
        state = Microsoft365Connector._user({'id': 'x', 'userPrincipalName': 'x@y', 'accountEnabled': True},
                                            None, timezone.now())
        self.assertIsNone(state['mfa_enabled'])
        resource = Resource(tenant=self.tenant, type='user_account', integration=integration,
                            state_json={'mfa_enabled': None, 'status': 'active'})
        from apps.compliance.engine.checks.s9_security import check_mfa_enforcement

        self.assertEqual(check_mfa_enforcement(self.tenant, resource)[0], 'needs_evidence')

    def test_a_foreign_next_link_is_refused(self):
        integration = self.m365()

        def handler(request):
            if request.url.host == 'login.microsoftonline.com':
                return httpx.Response(200, json={'access_token': 't'})
            return httpx.Response(200, json={'value': [], '@odata.nextLink': 'https://evil.example/steal'})
        row = sync.run(integration, connector=Microsoft365Connector(integration,
                                                                    transport=httpx.MockTransport(handler)))
        self.assertEqual(row.status, 'error')
        self.assertIn('next-page link', row.error)


@mock_aws
class AwsTests(ConnectorBase):
    def setUp(self):
        super().setUp()
        self.integration = Integration.objects.create(tenant=self.tenant, type='aws', status='pending',
                                                      config_json={'regions': ['ap-south-1']})
        self.integration.set_credential(json.dumps({'access_key_id': 'testing', 'secret_access_key': 'testing'}))
        self.integration.save()
        s3 = boto3.client('s3', region_name='us-east-1', aws_access_key_id='testing', aws_secret_access_key='testing')
        s3.create_bucket(Bucket='private-records', CreateBucketConfiguration={'LocationConstraint': 'ap-south-1'})
        s3.put_public_access_block(Bucket='private-records', PublicAccessBlockConfiguration={
            'BlockPublicAcls': True, 'IgnorePublicAcls': True, 'BlockPublicPolicy': True,
            'RestrictPublicBuckets': True})
        s3.put_bucket_encryption(Bucket='private-records', ServerSideEncryptionConfiguration={
            'Rules': [{'ApplyServerSideEncryptionByDefault': {'SSEAlgorithm': 'aws:kms'}}]})
        s3.create_bucket(Bucket='public-site')
        s3.put_bucket_policy(Bucket='public-site', Policy=json.dumps({
            'Version': '2012-10-17', 'Statement': [{'Effect': 'Allow', 'Principal': '*', 'Action': 's3:GetObject',
                                                    'Resource': 'arn:aws:s3:::public-site/*'}]}))
        rds = boto3.client('rds', region_name='ap-south-1', aws_access_key_id='testing',
                           aws_secret_access_key='testing')
        common = {'DBInstanceClass': 'db.t3.micro', 'Engine': 'postgres', 'MasterUsername': 'dbadmin',
                  'MasterUserPassword': 'not-a-real-password', 'AllocatedStorage': 20}
        rds.create_db_instance(DBInstanceIdentifier='core-db', StorageEncrypted=True, PubliclyAccessible=False,
                               Tags=[{'Key': 'HoldsCritical', 'Value': 'true'}], **common)
        rds.create_db_instance(DBInstanceIdentifier='legacy-db', StorageEncrypted=False, PubliclyAccessible=True,
                               **common)

    def test_moto_account_gives_the_right_results(self):
        row = sync.run(self.integration, connector=AwsConnector(self.integration))
        self.assertEqual(row.status, 'success', row.error)
        self.assertEqual(self.latest('T-CLD-S3-PUBLIC', 'arn:aws:s3:::private-records').status, 'pass')
        self.assertEqual(self.latest('T-CLD-S3-PUBLIC', 'arn:aws:s3:::public-site').status, 'fail')
        self.assertEqual(self.latest('T-CLD-S3-ENC', 'arn:aws:s3:::private-records').status, 'pass')
        dbs = {r.name: r.external_id for r in Resource.objects.for_tenant(self.tenant).filter(type='database')}
        self.assertEqual(self.latest('T-CLD-RDS-ENC', dbs['core-db']).status, 'pass')
        self.assertEqual(self.latest('T-CLD-RDS-ENC', dbs['legacy-db']).status, 'fail')
        self.assertEqual(self.latest('T-CLD-RDS-PUBLIC', dbs['legacy-db']).status, 'fail')
        self.assertEqual(self.latest('T-CLD-RDS-PUBLIC', dbs['core-db']).status, 'pass')
        # ap-south-1 is Mumbai: critical data there is outside Pakistan (s.31(2)).
        self.assertEqual(self.latest('T-XB-01', dbs['core-db']).status, 'fail')
        store = DataStore.objects.for_tenant(self.tenant).get(resource__external_id=dbs['core-db'])
        self.assertEqual((store.country, store.in_pakistan, store.kind), ('IN', False, 'database'))

    def test_a_rerun_keeps_the_organisations_classification(self):
        sync.run(self.integration, connector=AwsConnector(self.integration))
        store = DataStore.objects.for_tenant(self.tenant).get(name='legacy-db')
        store.classification_status = 'critical'
        store.save()
        sync.run(self.integration, connector=AwsConnector(self.integration))
        store.refresh_from_db()
        self.assertEqual(store.classification_status, 'critical')

    def test_a_bucket_gone_from_the_account_is_withdrawn(self):
        sync.run(self.integration, connector=AwsConnector(self.integration))
        boto3.client('s3', region_name='us-east-1', aws_access_key_id='testing',
                     aws_secret_access_key='testing').delete_bucket(Bucket='public-site')
        row = sync.run(self.integration, connector=AwsConnector(self.integration))
        self.assertEqual(row.summary_json['removed'], 1)
        self.assertFalse(Resource.objects.for_tenant(self.tenant).filter(name='public-site').exists())
        self.assertEqual(self.latest('T-CLD-S3-PUBLIC', 'arn:aws:s3:::public-site').status, 'not_applicable')


class PassToFailTests(ConnectorBase):
    def test_pass_to_fail_creates_a_task_and_an_alert(self):
        integration = self.google()
        sync.run(integration, connector=GoogleWorkspaceConnector(integration, transport=google_transport()))
        self.assertEqual(self.latest('T-IDP-ADMIN-MFA', 'google:1001').status, 'pass')
        source = 'T-IDP-ADMIN-MFA:google:1001'
        self.assertFalse(Task.objects.for_tenant(self.tenant).filter(source_id=source).exists())

        transport = google_transport(**{'1001': {'isEnrolledIn2Sv': False}})
        sync.run(integration, connector=GoogleWorkspaceConnector(integration, transport=transport))
        self.assertEqual(self.latest('T-IDP-ADMIN-MFA', 'google:1001').status, 'fail')
        self.assertTrue(Task.objects.for_tenant(self.tenant).filter(source_id=source, status='open').exists())
        alert = Alert.objects.for_tenant(self.tenant).get(type='check_failed', title__startswith='T-IDP-ADMIN-MFA')
        self.assertIn('google:1001', alert.message)


class CredentialSecrecyTests(ConnectorBase):
    def test_credentials_never_appear_in_api_responses(self):
        resp = self.eng_api.post('/api/v1/integrations', {
            'type': 'microsoft365',
            'credential': {'tenant_id': 'contoso-tenant-id', 'client_id': 'app-id', 'client_secret': SECRET},
        }, format='json')
        self.assertEqual(resp.status_code, 201, resp.content)
        pk = resp.json()['id']
        self.assertTrue(resp.json()['has_credential'])
        stored = Integration.objects.get(pk=pk)
        self.assertNotIn(SECRET, stored.credential_enc)  # encrypted at rest
        with mock.patch.object(sync, 'get_connector',
                               lambda i: Microsoft365Connector(i, transport=m365_transport())):
            run = self.eng_api.post(f'/api/v1/integrations/{pk}/run')
        self.assertEqual(run.status_code, 202, run.content)
        for path in ('/api/v1/integrations', f'/api/v1/integrations/{pk}', f'/api/v1/integrations/{pk}/runs'):
            body = self.api.get(path).content.decode()
            self.assertNotIn(SECRET, body)
            self.assertNotIn('credential_enc', body)
        self.assertNotIn(SECRET, run.content.decode())

    def test_credentials_never_appear_in_errors_or_logs(self):
        integration = self.m365()

        class Leaky:
            def collect(self):
                raise ConnectorError(f'provider said: bad secret {SECRET}')

        with self.assertLogs('apps.integrations', level='INFO') as logs:
            row = sync.run(integration, connector=Leaky())
            sync.run(integration, connector=Microsoft365Connector(integration, transport=m365_transport(401)))
        integration.refresh_from_db()
        self.assertEqual((row.status, integration.status, integration.health), ('error', 'error', 'error'))
        self.assertIn('[redacted]', row.error)
        everything = ' '.join(logs.output) + row.error + integration.last_error + json.dumps(
            [r.__dict__ for r in logs.records], default=str)
        self.assertNotIn(SECRET, everything)
        self.assertIn('HTTP 401', integration.last_error)
        body = self.api.get('/api/v1/integrations').content.decode()
        self.assertNotIn(SECRET, body)
        self.assertTrue(Alert.objects.for_tenant(self.tenant).filter(type='connector_error').exists())

    def test_an_unexpected_exception_message_is_never_stored(self):
        integration = self.m365()

        class Broken:
            def collect(self):
                raise RuntimeError(f'traceback text with {SECRET}')

        row = sync.run(integration, connector=Broken())
        self.assertEqual(row.error, 'Unexpected error in the connector (RuntimeError).')


class SchedulerAndRetryTests(ConnectorBase):
    def test_transient_errors_are_retried_then_marked_error(self):
        integration = self.google()
        calls = []

        class Flaky:
            def collect(self):
                calls.append(1)
                raise TransientConnectorError('Google Workspace returned HTTP 503; will retry.')

        with mock.patch.object(sync, 'get_connector', lambda i: Flaky()):
            with self.assertRaises(TransientConnectorError):
                tasks.run_integration.delay(str(integration.pk))
        integration.refresh_from_db()
        self.assertEqual(len(calls), tasks.MAX_RETRIES + 1)
        self.assertEqual((integration.status, integration.consecutive_failures), ('error', tasks.MAX_RETRIES + 1))
        self.assertEqual(ConnectorRun.objects.for_tenant(self.tenant).filter(status='error').count(), 4)

    def test_a_retry_that_succeeds_leaves_the_integration_healthy(self):
        integration = self.google()
        attempts = []

        def connector(i):
            attempts.append(1)
            if len(attempts) == 1:
                class Once:
                    def collect(self):
                        raise TransientConnectorError('timeout')
                return Once()
            return GoogleWorkspaceConnector(i, transport=google_transport())

        with mock.patch.object(sync, 'get_connector', connector):
            tasks.run_integration.delay(str(integration.pk))
        integration.refresh_from_db()
        self.assertEqual((integration.status, integration.consecutive_failures, integration.health),
                         ('active', 0, 'ok'))

    def test_schedule_queues_only_enabled_daily_live_integrations(self):
        daily = self.google()
        self.google(schedule='manual')
        self.google(status='disabled')
        Integration.objects.create(tenant=self.tenant, type='aws', status='pending')  # no credential
        Integration.objects.create(tenant=self.tenant, type='device_agent', status='active')
        other = make_minimal_tenant(name='Other Org')
        Integration.objects.create(tenant=other, type='okta', status='active')
        with mock.patch.object(tasks.run_integration, 'delay') as delay:
            self.assertEqual(tasks.run_scheduled(), 1)
        delay.assert_called_once_with(str(daily.pk))

    def test_beat_schedule_is_daily(self):
        from django.conf import settings

        entry = settings.CELERY_BEAT_SCHEDULE['connectors-daily']
        self.assertEqual(entry['task'], 'apps.integrations.tasks.run_scheduled')
        self.assertEqual(entry['schedule'].hour, {2})

    def test_disabled_integration_is_skipped_by_the_task(self):
        integration = self.google(status='disabled')
        self.assertIsNone(tasks.run_integration.delay(str(integration.pk)).get())
        self.assertFalse(ConnectorRun.objects.filter(integration=integration).exists())

    def test_health(self):
        i = Integration(type='aws', status='active', last_sync_at=timezone.now() - timedelta(days=3))
        self.assertEqual(i.health, 'stale')
        self.assertEqual(Integration(type='aws', status='pending').health, 'not_run')


class IntegrationApiTests(ConnectorBase):
    AWS = {'type': 'aws', 'credential': {'role_arn': 'arn:aws:iam::123456789012:role/PakComplyAudit',
                                         'external_id': 'ext-123'}, 'config_json': {'regions': ['ap-south-1']}}

    def test_roles(self):
        for role in ('dpo', 'auditor', 'employee'):
            api = client_for(member(self.tenant, role))
            self.assertEqual(api.post('/api/v1/integrations', self.AWS, format='json').status_code, 403, role)
        self.assertEqual(client_for(member(self.tenant, 'employee')).get('/api/v1/integrations').status_code, 403)
        for role in ('dpo', 'auditor', 'engineer', 'admin'):
            self.assertEqual(client_for(member(self.tenant, role)).get('/api/v1/integrations').status_code, 200)
        created = self.api.post('/api/v1/integrations', self.AWS, format='json')
        self.assertEqual(created.status_code, 201, created.content)
        pk = created.json()['id']
        auditor = client_for(member(self.tenant, 'auditor'))
        self.assertEqual(auditor.patch(f'/api/v1/integrations/{pk}', {'schedule': 'manual'},
                                       format='json').status_code, 403)
        self.assertEqual(auditor.delete(f'/api/v1/integrations/{pk}').status_code, 403)
        self.assertEqual(auditor.post(f'/api/v1/integrations/{pk}/run').status_code, 403)
        dpo = client_for(member(self.tenant, 'dpo'))
        self.assertEqual(dpo.post(f'/api/v1/integrations/{pk}/run').status_code, 403)

    def test_other_tenants_integrations_are_invisible(self):
        other = make_minimal_tenant(name='Other Org')
        theirs = Integration.objects.create(tenant=other, type='aws', status='active')
        self.assertEqual(self.api.get(f'/api/v1/integrations/{theirs.pk}').status_code, 404)
        self.assertEqual(self.api.post(f'/api/v1/integrations/{theirs.pk}/run').status_code, 404)
        self.assertEqual(self.api.delete(f'/api/v1/integrations/{theirs.pk}').status_code, 404)
        self.assertEqual(self.api.get(f'/api/v1/integrations/{uuid.uuid4()}').status_code, 404)

    def test_validation(self):
        bad = [
            {'type': 'aws', 'credential': {'role_arn': 'not-an-arn', 'external_id': 'x'}},
            {'type': 'aws', 'credential': {'access_key_id': 'only-half'}},
            {'type': 'aws'},
            {'type': 'microsoft365', 'credential': {'tenant_id': 'a/../b', 'client_id': 'c', 'client_secret': 'd'}},
            {'type': 'google_workspace', 'credential': {'client_email': 'a@b', 'private_key': 'x'},
             'config_json': {'admin_email': 'a@b.pk'}},
            {'type': 'google_workspace', 'credential': {'client_email': 'a@b', 'private_key': 'PRIVATE KEY'}},
            {**self.AWS, 'config_json': {'regions': ['../etc']}},
            {**self.AWS, 'config_json': {'token_url': 'https://evil.example'}},
            {**self.AWS, 'type': 'okta'},
        ]
        for body in bad:
            self.assertEqual(self.api.post('/api/v1/integrations', body, format='json').status_code, 400, body)

    def test_delete_disables_and_wipes_the_credential(self):
        pk = self.api.post('/api/v1/integrations', self.AWS, format='json').json()['id']
        self.assertEqual(self.api.delete(f'/api/v1/integrations/{pk}').status_code, 204)
        i = Integration.objects.get(pk=pk)
        self.assertEqual((i.status, i.credential_enc, i.health), ('disabled', '', 'disabled'))
        self.assertEqual(self.api.post(f'/api/v1/integrations/{pk}/run').status_code, 400)
        # re-enabling needs a new credential first
        self.assertEqual(self.api.patch(f'/api/v1/integrations/{pk}', {'enabled': True},
                                        format='json').status_code, 400)
        resp = self.api.patch(f'/api/v1/integrations/{pk}', {'enabled': True, 'credential': self.AWS['credential']},
                              format='json')
        self.assertEqual((resp.status_code, resp.json()['status']), (200, 'pending'))

    def test_run_now_records_a_manual_run_and_is_audited(self):
        integration = self.google()
        with mock.patch.object(sync, 'get_connector',
                               lambda i: GoogleWorkspaceConnector(i, transport=google_transport())):
            resp = self.eng_api.post(f'/api/v1/integrations/{integration.pk}/run')
        self.assertEqual(resp.status_code, 202, resp.content)
        self.assertEqual((resp.json()['health'], resp.json()['last_run']['trigger']), ('ok', 'manual'))
        runs = self.api.get(f'/api/v1/integrations/{integration.pk}/runs').json()
        self.assertEqual(runs[0]['summary_json']['resources'], 4)
        self.assertNotIn('raw_json', runs[0])
        from apps.tenancy.models import AuditLog

        self.assertTrue(AuditLog.objects.filter(action='integration_run_requested').exists())

    def test_run_now_with_a_failing_provider_returns_the_error_state(self):
        integration = self.m365()
        with mock.patch.object(sync, 'get_connector',
                               lambda i: Microsoft365Connector(i, transport=m365_transport(503))):
            resp = self.eng_api.post(f'/api/v1/integrations/{integration.pk}/run')
        self.assertEqual(resp.status_code, 202)
        self.assertEqual(resp.json()['health'], 'error')
        self.assertNotIn(SECRET, resp.content.decode())

