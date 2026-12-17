"""
Test-wide setup.

On PostgreSQL, code that runs outside an HTTP request (here: test setup and
assertions) is maintenance code, like a management command: it may see and
write every tenant's rows (``app.bypass_rls = 'on'``). Every request still
runs with only its own tenant visible, because ``TenantRLSMiddleware`` sets
the tenant and turns the bypass off for the request, then restores this
state. The isolation tests in ``apps/core/tests/test_rls.py`` switch the
bypass off themselves.

This used to rely on the setting left behind by ``pre_migrate``, which does
not survive a new database connection. Setting it on every new connection
makes it reliable. It is never loaded outside the test suite.
"""
from django.db.backends.signals import connection_created


def _tests_run_as_maintenance_code(sender, connection, **kwargs):
    if connection.vendor == 'postgresql':
        with connection.cursor() as cursor:
            cursor.execute("SELECT set_config('app.bypass_rls', 'on', false)")


connection_created.connect(_tests_run_as_maintenance_code, dispatch_uid='pakcomply_tests_bypass_rls')
