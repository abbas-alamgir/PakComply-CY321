"""Phase 9: seed_demo builds the Section 17 demo organisation."""
import io
import tempfile

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings

from apps.compliance.models import Finding, Mismatch, TestResult
from apps.inventory.models import DataStore, Device, ProcessingActivity, Vendor
from apps.privacy_ops.models import Alert, Breach, DataSubjectRequest
from apps.tenancy.models import Tenant, User

NAME = 'Demo Fintech (Pvt) Ltd'


@override_settings(DEBUG=True, MEDIA_ROOT=tempfile.mkdtemp())
class SeedDemoTests(TestCase):
    def seed(self, *args):
        out = io.StringIO()
        call_command('seed_demo', *args, stdout=out)
        return out.getvalue(), Tenant.objects.get(name=NAME)

    def test_demo_matches_section_17(self):
        out, t = self.seed()
        self.assertEqual(ProcessingActivity.objects.for_tenant(t).count(), 6)
        self.assertEqual(DataStore.objects.for_tenant(t).count(), 4)
        self.assertEqual(Vendor.objects.for_tenant(t).count(), 5)
        self.assertEqual(Vendor.objects.for_tenant(t).filter(contract_evidence__isnull=True).count(), 1)
        self.assertEqual(Device.objects.for_tenant(t).filter(disk_encrypted=False).count(), 1)
        self.assertEqual(Breach.objects.for_tenant(t).filter(status='open').count(), 1)
        self.assertEqual(DataSubjectRequest.objects.for_tenant(t).count(), 2)
        codes = set(Mismatch.objects.filter(tenant=t).values_list('question__code', flat=True))
        self.assertTrue({'Q-SEC-01', 'Q-SEC-09'} <= codes)  # MFA claim vs 3 users without MFA; disk encryption
        self.assertTrue(TestResult.objects.filter(tenant=t, test__code='T-XB-01', status='fail').exists())
        self.assertTrue(Finding.objects.filter(tenant=t, status='fail').exists())
        titles = list(Alert.objects.filter(tenant=t).values_list('title', flat=True))
        self.assertTrue(any('BR-0001' in x for x in titles))
        self.assertTrue(any('DSR-0002' in x and '80%' in x for x in titles))
        roles = set(User.objects.filter(tenant=t).values_list('role', flat=True))
        self.assertEqual(roles, {'admin', 'dpo', 'engineer', 'employee', 'auditor'})
        self.assertIn('admin@demofintech.pk', out)

    def test_second_run_needs_reset_and_reset_recreates(self):
        self.seed()
        with self.assertRaises(CommandError):
            call_command('seed_demo', stdout=io.StringIO())
        _, t = self.seed('--reset')
        self.assertEqual(Tenant.objects.filter(name=NAME).count(), 1)
        self.assertEqual(Vendor.objects.for_tenant(t).count(), 5)

    @override_settings(DEBUG=False)
    def test_refuses_with_debug_off(self):
        with self.assertRaises(CommandError):
            call_command('seed_demo', stdout=io.StringIO())
        self.assertFalse(Tenant.objects.filter(name=NAME).exists())
