from django.core.management.base import BaseCommand

from apps.privacy_ops import system_alerts
from apps.privacy_ops.clocks import check_clocks
from apps.tenancy.models import Tenant


class Command(BaseCommand):
    help = 'Raise deadline-clock alerts and write T-CLK results for every organisation (run every 15 minutes).'

    def handle(self, *args, **options):
        total = {'alerts': 0, 'results': 0}
        for tenant in Tenant.objects.all():
            out = check_clocks(tenant)
            out['alerts'] += system_alerts.scan(tenant)
            total = {k: total[k] + out[k] for k in total}
        self.stdout.write(f"alerts raised: {total['alerts']}, results written: {total['results']}")
