"""
DRF permission classes (AGENTS.md rule 3, BUILD_SPEC Section 12.3).

Roles are exactly: admin, dpo, engineer, employee, auditor.
Every view combines ``IsTenantMember`` (the default) with the role checks
it needs. Hiding a button in the UI is never the access control.
"""
from __future__ import annotations

from rest_framework.permissions import SAFE_METHODS, BasePermission

ADMIN = 'admin'
DPO = 'dpo'
ENGINEER = 'engineer'
EMPLOYEE = 'employee'
AUDITOR = 'auditor'
ALL_ROLES = (ADMIN, DPO, ENGINEER, EMPLOYEE, AUDITOR)

# Roles that must have MFA switched on before using the API (Section 13.1).
MFA_REQUIRED_ROLES = frozenset({ADMIN, DPO})


def mfa_setup_required(user) -> bool:
    return bool(
        user is not None
        and user.is_authenticated
        and user.role in MFA_REQUIRED_ROLES
        and not user.mfa_enabled
    )


class IsTenantMember(BasePermission):
    """
    An active user who belongs to an organisation and, if their role needs
    MFA, has set it up. Platform superusers without a tenant are refused:
    they use the Django admin.
    """

    message = 'You must be signed in to an organisation account.'

    def has_permission(self, request, view):
        user = request.user
        if not (user and user.is_authenticated):
            return False
        if user.status != 'active' or not user.is_active or user.tenant_id is None:
            return False
        if mfa_setup_required(user):
            self.message = 'Set up multi-factor authentication to continue.'
            self.code = 'mfa_setup_required'
            return False
        from apps.portal.access import auditor_blocked
        if auditor_blocked(user):
            self.message = 'Your auditor access has not started, has expired or was revoked.'
            self.code = 'auditor_grant_inactive'
            return False
        return True


class AuditorReadOnly(BasePermission):
    """Auditors may only read. Any write by an auditor returns 403."""

    message = 'Auditors have read-only access.'

    def has_permission(self, request, view):
        if request.method in SAFE_METHODS:
            return True
        return getattr(request.user, 'role', None) != AUDITOR


def role_required(*roles: str, read_roles: tuple[str, ...] | None = None) -> type[BasePermission]:
    """
    Permission allowing ``roles`` to write and ``read_roles`` (default: the
    same roles) to read.
    """
    write_roles = frozenset(roles)
    readers = frozenset(read_roles) if read_roles is not None else write_roles

    class _RolePermission(BasePermission):
        message = 'Your role does not allow this action.'

        def has_permission(self, request, view):
            role = getattr(request.user, 'role', None)
            allowed = readers if request.method in SAFE_METHODS else write_roles
            return role in allowed

    _RolePermission.__name__ = f"Role_{'_'.join(sorted(write_roles))}"
    return _RolePermission


# Named classes from AGENTS.md rule 3.
class IsComplianceLead(BasePermission):
    """Admins only."""

    message = 'Only the compliance lead (admin) can do this.'

    def has_permission(self, request, view):
        return getattr(request.user, 'role', None) == ADMIN


IsAuditorReadOnly = AuditorReadOnly


class IsITStaffViewer(BasePermission):
    """Admins and IT staff may write; every tenant member may read."""

    message = 'Only admins and IT staff can change this.'

    def has_permission(self, request, view):
        if request.method in SAFE_METHODS:
            return True
        return getattr(request.user, 'role', None) in (ADMIN, ENGINEER)
