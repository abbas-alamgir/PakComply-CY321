import hashlib

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings

from apps.core.testing import make_full_scope_tenant
from apps.evidence.models import Evidence


# Keep uploaded test files in memory so tests never write into backend/media/.
IN_MEMORY_STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.InMemoryStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}


@override_settings(STORAGES=IN_MEMORY_STORAGES)
class EvidenceVaultTests(TestCase):
    def setUp(self):
        self.tenant = make_full_scope_tenant()

    def test_evidence_vault_hash_computation_and_immutability(self):
        dummy_content = b"Encrypted Database Configuration Proof 2026"
        expected_hash = hashlib.sha256(dummy_content).hexdigest()
        uploaded_file = SimpleUploadedFile("config_proof.txt", dummy_content, content_type="text/plain")

        evidence = Evidence.objects.create(
            tenant=self.tenant,
            file=uploaded_file,
            file_name="config_proof.txt",
            source="upload",
        )

        # Automated SHA-256 fingerprinting
        self.assertEqual(evidence.hash, expected_hash)
        self.assertEqual(evidence.file_size, len(dummy_content))

        # Immutability: deletion forbidden
        with self.assertRaises(ValidationError):
            evidence.delete()

        # Immutability: modification forbidden
        with self.assertRaises(ValidationError):
            evidence.file_name = "tampered_name.txt"
            evidence.save()

