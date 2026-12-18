from celery import shared_task

from . import services


@shared_task
def purge_tenants():
    """Daily: remove organisations whose 30-day deletion date has passed."""
    return services.purge_due()
