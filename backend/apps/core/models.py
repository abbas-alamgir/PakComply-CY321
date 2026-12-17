"""
Core has no models of its own. This module must exist anyway: Django sends the
pre_migrate and post_migrate signals only to apps with a models module, and
core's post_migrate handler is what applies row-level security and the
append-only triggers on PostgreSQL (apps/core/rls.py).
"""
