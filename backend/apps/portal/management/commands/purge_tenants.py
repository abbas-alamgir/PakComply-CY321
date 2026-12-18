from django.core.management.base import BaseCommand

from apps.portal import services


class Command(BaseCommand):
    help = 'Delete organisations whose scheduled deletion date has passed (BUILD_SPEC 13.9).'

    def handle(self, *args, **options):
        result = services.purge_due()
        for tenant_id, outcome in result.items():
            self.stdout.write(f'{tenant_id}: {outcome}')
        self.stdout.write(self.style.SUCCESS(f'{len(result)} organisation(s) processed.'))
