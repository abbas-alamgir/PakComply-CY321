"""
python manage.py seed_demo  (BUILD_SPEC Section 17)

Creates "Demo Fintech (Pvt) Ltd" with enough data to show every screen:
activities, data stores, vendors, a weak privacy notice, an MFA mismatch,
devices, an open breach at hour 50, two data subject requests and one user per
role. Development and demos only: it refuses to run when DEBUG is off unless
--force is given, and the demo passwords are printed to the console.
"""
from __future__ import annotations

import hashlib
import secrets
from datetime import timedelta

from django.conf import settings
from django.core.files.base import ContentFile
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

DEMO_NAME = 'Demo Fintech (Pvt) Ltd'

ROLES = [
    ('admin', 'Ayesha Khan', 'admin@demofintech.pk'),
    ('dpo', 'Bilal Ahmed', 'dpo@demofintech.pk'),
    ('engineer', 'Sana Iqbal', 'it@demofintech.pk'),
    ('employee', 'Usman Tariq', 'staff@demofintech.pk'),
    ('auditor', 'Hira Malik', 'auditor@demofintech.pk'),
]

# Items (d) cross-border transfers and (f) third parties are left out on purpose.
POLICY_TEXT = """Demo Fintech (Pvt) Ltd Privacy Notice

The information we collect: your name, email address, phone number, CNIC and bank account details.
We collect your personal data directly from you when you open an account or use our mobile app.
Our legal basis is the contract we have with you. We retain your personal data for 7 years after
your account closes, as banking rules require.
You have the right to access, correct or erase your data. Contact our data protection officer at
dpo@demofintech.pk. You may restrict the processing of your data or opt out of marketing.
Providing your CNIC is mandatory to open an account. If you do not provide it we cannot open the account.
You can withdraw your consent to marketing at any time. Complaints can be sent to dpo@demofintech.pk.
We do not knowingly collect data about children.
"""


def checks(now, disk='on'):
    return {
        'disk_encryption': {'status': disk, 'method': 'bitlocker'},
        'os': {'caption': 'Microsoft Windows 11 Pro', 'version': '10.0.22631', 'build': '22631'},
        'last_patch_date': {'date': (now - timedelta(days=6)).date().isoformat()},
        'firewall': {'profiles': [{'name': n, 'enabled': True} for n in ('Domain', 'Private', 'Public')]},
        'antivirus': {'antivirus_enabled': True, 'realtime_enabled': True,
                      'signature_updated': (now - timedelta(days=1)).isoformat()},
        'screen_lock': {'timeout_seconds': 600, 'secure': True},
        'local_admins': {'members': ['PC\\Administrator']},
    }


class Command(BaseCommand):
    help = 'Create the "Demo Fintech (Pvt) Ltd" demo organisation (development only).'

    def add_arguments(self, parser):
        parser.add_argument('--reset', action='store_true', help='Delete the demo organisation first.')
        parser.add_argument('--force', action='store_true', help='Run even when DEBUG is off.')
        parser.add_argument('--password', default='',
                            help='Give every demo account this password instead of random ones (E2E tests).')
        parser.add_argument('--resources', type=int, default=0,
                            help='Also add this many extra inventory resources (for the load test).')

    def handle(self, *args, **opts):
        if not settings.DEBUG and not opts['force']:
            raise CommandError('seed_demo is for development. Pass --force to run it with DEBUG off.')
        from apps.core import rls
        from apps.tenancy.models import Tenant

        with rls.rls_bypass():
            existing = Tenant.objects.filter(name=DEMO_NAME).first()
            if existing and not opts['reset']:
                raise CommandError(f'"{DEMO_NAME}" already exists. Use --reset to recreate it.')
            if existing:
                from apps.portal.services import purge_tenant
                # Demo data only: treat every retention period as over so the old copy goes completely.
                purge_tenant(existing, now=timezone.now() + timedelta(days=365 * 100))
            call_command('load_rulebook', verbosity=0)
            passwords = self._seed(opts['password'])
            if opts['resources']:
                self._bulk_resources(opts['resources'])
        self.stdout.write(self.style.SUCCESS(f'\nCreated {DEMO_NAME}. Demo accounts (development only):'))
        for role, email, password in passwords:
            self.stdout.write(f'  {role:<9} {email:<26} {password}')
        self.stdout.write('Admin and DPO are asked to set up MFA at first sign-in. '
                          'Auditor access lasts 30 days.')

    # ------------------------------------------------------------------
    @transaction.atomic
    def _seed(self, fixed_password=None):
        from apps.tenancy.models import Tenant, User

        now = timezone.now()
        tenant = Tenant.objects.create(
            name=DEMO_NAME, sector='Financial services', size='51-250', approx_data_subjects='>100k',
            role='controller', significant_flag=True, handles_children=False, handles_sensitive=True,
            handles_critical=True, sends_data_abroad=True, uses_automated_decisions=False,
            processes_biometric_data=False, hosting_region='pk', onboarded_at=now,
        )
        users, passwords = {}, []
        for role, name, email in ROLES:
            password = fixed_password or secrets.token_urlsafe(12)
            users[role] = User.objects.create_user(username=email, email=email, password=password, name=name,
                                                   tenant=tenant, role=role)
            passwords.append((role, email, password))
        from apps.core.testing import grant_auditor
        grant_auditor(users['auditor'])

        self._inventory(tenant, users['dpo'], now)
        self._identity_and_cloud(tenant)
        assessment = self._assessment(tenant, users['admin'])
        self._devices(tenant, users, now)
        self._privacy_ops(tenant, users['dpo'], now)

        from apps.compliance import rule_engine
        from apps.inventory.data_tests import run_data_tests
        from apps.privacy_ops.clocks import check_clocks
        run_data_tests(tenant)
        check_clocks(tenant)
        rule_engine.evaluate(assessment)
        return passwords

    def _bulk_resources(self, count):
        from apps.inventory.models import Resource
        from apps.tenancy.models import Tenant

        tenant = Tenant.objects.get(name=DEMO_NAME)
        kinds = ['vm', 'storage', 'database', 'user_account', 'repo']
        Resource.objects.bulk_create([
            Resource(tenant=tenant, type=kinds[i % len(kinds)], external_id=f'load:{i}', name=f'load-test-{i}',
                     region='me-central-1', state_json={'provider': 'aws'})
            for i in range(count)
        ], batch_size=1000)
        self.stdout.write(f'Added {count} extra resources for the load test.')

    def _evidence(self, tenant, user, title, body):
        from apps.evidence.models import Evidence
        from apps.evidence.services import retention_until

        data = body.encode()
        ev = Evidence(tenant=tenant, uploaded_by=user, source='upload', title=title,
                      file_name=f'{title.lower().replace(" ", "_")}.txt', mime_type='text/plain',
                      file_size=len(data), hash=hashlib.sha256(data).hexdigest(),
                      retention_until=retention_until(tenant))
        ev.file.save(ev.file_name, ContentFile(data), save=False)
        ev.save()
        return ev

    def _inventory(self, tenant, dpo, now):
        from apps.inventory import policy_analyzer
        from apps.inventory.models import (
            CrossBorderTransfer,
            DataCategory,
            DataStore,
            PolicyDocument,
            ProcessingActivity,
            Vendor,
        )

        cats = {c.code: c for c in DataCategory.objects.filter(tenant__isnull=True)}
        activities = [
            ('Customer onboarding (KYC)', 'Verify identity before opening an account', 'legal_obligation',
             ['name', 'cnic', 'contact_phone', 'photo'], 2555, False),
            ('Payments and transfers', 'Move money on the customer\'s instruction', 'contract',
             ['name', 'financial', 'purchase_history'], 2555, False),
            ('Customer support CRM', 'Answer customer questions', 'contract',
             ['name', 'contact_email', 'contact_phone', 'communications'], 730, True),
            ('Marketing emails', 'Send product offers', 'consent', ['name', 'contact_email'], 365, False),
            ('Staff payroll', 'Pay staff salaries', 'contract', ['name', 'employment', 'financial'], 2555, False),
            ('Fraud monitoring', 'Detect unusual transactions', 'legitimate_interest',
             ['financial', 'online_identifier', 'location'], None, False),  # no retention: a finding
        ]
        made = {}
        for name, purpose, basis, codes, days, abroad in activities:
            a = ProcessingActivity.objects.create(
                tenant=tenant, name=name, purpose=purpose, legal_basis=basis, subject_types=['customers'],
                retention_period_days=days, retention_mechanism='Scheduled deletion job' if days else '',
                cross_border=abroad, destination_countries=['US'] if abroad else [], owner=dpo,
                explicit_consent_obtained=basis != 'legitimate_interest',
                sensitive_condition='Explicit consent' if 'cnic' in codes or 'financial' in codes else '',
            )
            a.categories.set([cats[c] for c in codes if c in cats])
            made[name] = a

        DataStore.objects.create(tenant=tenant, name='Core banking DB', kind='database', provider='on-prem',
                                 region='pk', country='PK', in_pakistan=True, encrypted_at_rest=True)
        DataStore.objects.create(tenant=tenant, name='KYC documents bucket', kind='bucket', provider='aws',
                                 region='eu-west-1', country='IE', in_pakistan=False, encrypted_at_rest=True)
        DataStore.objects.create(tenant=tenant, name='Payroll file share', kind='file_share', provider='on-prem',
                                 region='pk', country='PK', in_pakistan=True, encrypted_at_rest=False)
        DataStore.objects.create(tenant=tenant, name='Support CRM', kind='saas', provider='SalesCloud',
                                 region='us-east-1', country='US', in_pakistan=False, encrypted_at_rest=True)

        vendors = [('SalesCloud CRM', 'US'), ('PayLink Gateway', 'PK'), ('CloudMail', 'IE'),
                   ('SecurePrint Couriers', 'PK'), ('QuickSMS', 'PK')]
        crm = None
        for i, (name, country) in enumerate(vendors):
            contract = None if name == 'QuickSMS' else self._evidence(
                tenant, dpo, f'{name} contract', f'Data processing agreement with {name}.')
            v = Vendor.objects.create(tenant=tenant, name=name, country=country, contract_evidence=contract,
                                      last_review_at=now - timedelta(days=60 + 30 * i))
            crm = crm or v
        CrossBorderTransfer.objects.create(tenant=tenant, activity=made['Customer support CRM'], vendor=crm,
                                           destination_country='US', data_class='ordinary',
                                           basis='binding_contract', evidence=crm.contract_evidence)

        doc = PolicyDocument.objects.create(tenant=tenant, source='paste', text=POLICY_TEXT,
                                            text_hash=hashlib.sha256(POLICY_TEXT.encode()).hexdigest(),
                                            language='en')
        policy_analyzer.analyse(doc)

    def _identity_and_cloud(self, tenant):
        from apps.compliance.engine import ingest

        accounts = [('ayesha', True, True), ('bilal', True, False), ('sana', True, False),
                    ('usman', False, False), ('zara', False, False), ('farhan', False, True)]
        for login, mfa, admin in accounts:
            email = f'{login}@demofintech.pk'
            ingest.observe(tenant, type_='user_account', external_id=f'gws:{email}', name=email, prefix='T-IDP-',
                           state={'email': email, 'mfa_enabled': mfa, 'is_admin': admin, 'status': 'active',
                                  'days_since_last_login': 3})
        bucket = ingest.store(tenant, type_='storage', external_id='arn:aws:s3:::demo-kyc-documents',
                              name='demo-kyc-documents', region='eu-west-1', tags={'data': 'critical'},
                              state={'provider': 'aws', 'holds_critical': True, 'encrypted': True,
                                     'public_access_blocked': True})
        ingest.evaluate(tenant, bucket, codes=['T-XB-01', 'T-CLD-S3-ENC', 'T-CLD-S3-PUBLIC'])

    def _assessment(self, tenant, admin):
        from apps.compliance import questionnaire

        assessment = questionnaire.start_assessment(tenant, admin)
        weaker = {'Q-SEC-03': 'partial', 'Q-SEC-05': 'no'}
        for q in questionnaire.applicable_questions(tenant, assessment.framework):
            if q.answer_type == 'yes_no_partial_na':
                value = weaker.get(q.code, 'yes')
            elif q.answer_type == 'choice' and q.choices:
                value = q.choices[0]
            elif q.answer_type == 'number':
                value = '1'
            else:
                value = 'See the attached policy.'
            try:
                questionnaire.save_answer(assessment, q, value, '', admin)
            except questionnaire.QuestionnaireError:
                continue
        return assessment

    def _devices(self, tenant, users, now):
        from apps.compliance.engine import ingest
        from apps.inventory.models import Device

        for host, disk in (('DF-LT-001', 'on'), ('DF-LT-002', 'on'), ('DF-LT-003', 'off')):
            state = {'os': 'Windows', 'os_version': '10.0.22631', 'hostname': host, 'agent_version': '1.0.0',
                     'checks': checks(now, disk)}
            d = Device.objects.create(tenant=tenant, hostname=host, os='Windows', os_version='10.0.22631',
                                      disk_encrypted=disk == 'on', screen_lock=True, agent_last_check=now,
                                      agent_version='1.0.0', state_json=state, enrolled_at=now)
            ingest.observe(tenant, type_='device', external_id=d.resource_id, name=host, state=state,
                           prefix='T-DEV-')

    def _privacy_ops(self, tenant, dpo, now):
        from apps.privacy_ops import clocks
        from apps.privacy_ops.models import Breach, DataSubjectRequest

        aware = now - timedelta(hours=50)
        Breach.objects.create(
            tenant=tenant, reference='BR-0001', detected_at=aware - timedelta(hours=2), aware_at=aware,
            description='A support agent\'s laptop with an unencrypted customer export was stolen.',
            approx_subjects=1200, approx_records=1200, consequences='Names and phone numbers may be exposed.',
            measures='Account passwords reset; device remote-wipe requested.', owner=dpo,
        )
        for ref, kind, days_ago in (('DSR-0001', 'access', 5), ('DSR-0002', 'erasure', 12)):
            received = now - timedelta(days=days_ago)
            DataSubjectRequest.objects.create(
                tenant=tenant, reference=ref, type=kind, received_at=received, owner=dpo,
                due_at=received + clocks.duration(clocks.request_kind(kind)),
            )
