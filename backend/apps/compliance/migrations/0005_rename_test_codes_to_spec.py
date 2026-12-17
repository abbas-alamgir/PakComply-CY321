"""Rename the engine's test codes to the codes in BUILD_SPEC 8.7-8.9, keeping existing results."""
from django.db import migrations

RENAMES = {
    'T-SEC-STORAGE-ENCRYPT': 'T-CLD-S3-ENC',
    'T-SEC-STORAGE-NO-PUBLIC': 'T-CLD-S3-PUBLIC',
    'T-SEC-DB-ENCRYPT': 'T-CLD-RDS-ENC',
    'T-ID-MFA-ENFORCED': 'T-IDP-MFA-ALL',
    'T-ID-OFFBOARDING': 'T-IDP-INACTIVE-90',
    'T-DEV-DISK-ENCRYPT': 'T-DEV-DISK-ENC',
    'T-DEV-SCREEN-LOCK': 'T-DEV-SCREENLOCK',
}


def _rename(apps, mapping):
    TestDefinition = apps.get_model('compliance', 'TestDefinition')
    Task = apps.get_model('compliance', 'Task')
    for old, new in mapping.items():
        if TestDefinition.objects.filter(code=new).exists():
            continue
        TestDefinition.objects.filter(code=old).update(code=new)
        # Tasks reference their test as "<code>:<resource>".
        for task in Task.objects.filter(source_type='test_result', source_id__startswith=f'{old}:'):
            task.source_id = new + task.source_id[len(old):]
            task.save(update_fields=['source_id'])


def forwards(apps, schema_editor):
    _rename(apps, RENAMES)


def backwards(apps, schema_editor):
    _rename(apps, {new: old for old, new in RENAMES.items()})


class Migration(migrations.Migration):
    dependencies = [('compliance', '0004_phase1_rulebook_questionnaire')]
    operations = [migrations.RunPython(forwards, backwards)]
