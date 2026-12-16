"""
Re-encrypt every stored secret with the current primary Fernet key
(BUILD_SPEC Section 13.3, docs/runbooks/key_rotation.md).

1. Put the new key first in FERNET_KEYS, keeping the old key after it.
2. Run: python manage.py rotate_fernet_keys
3. Remove the old key from FERNET_KEYS.
"""
from django.core.management.base import BaseCommand
from django.db import transaction

from apps.core import rls
from apps.core.crypto import rotate_str
from apps.integrations.models import Integration
from apps.tenancy.models import User


class Command(BaseCommand):
    help = 'Re-encrypt stored secrets (MFA secrets, connector credentials) with the primary key.'

    def handle(self, *args, **options):
        counts = {'users': 0, 'integrations': 0}
        with rls.rls_bypass(), transaction.atomic():
            for user in User.objects.exclude(mfa_secret_enc='').only('pk', 'mfa_secret_enc'):  # nosec B106 - empty filter value, not a password
                user.mfa_secret_enc = rotate_str(user.mfa_secret_enc)
                user.save(update_fields=['mfa_secret_enc'])
                counts['users'] += 1
            for integration in Integration.all_objects.exclude(credential_enc='').only('pk', 'credential_enc'):
                integration.credential_enc = rotate_str(integration.credential_enc)
                integration.save(update_fields=['credential_enc'])
                counts['integrations'] += 1
        self.stdout.write(self.style.SUCCESS(
            f"Re-encrypted {counts['users']} MFA secrets and {counts['integrations']} connector credentials."
        ))
