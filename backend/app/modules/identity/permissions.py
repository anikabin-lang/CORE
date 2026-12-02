"""Roles and permissions (AUTH_AND_ACCESS_CONTROL.md §2-§3).

Endpoints declare the ``Permission`` they need and never check role names.
This module is the only place roles map to permissions.

Authentication (who the user is) is the session; authorisation (what they may
do) is: an **active** membership in the organisation in the path, whose role
grants the endpoint's permission. Both are checked on every request, so a
role change or a revoked membership takes effect on the next request.
"""

from __future__ import annotations

from enum import StrEnum

from app.core.errors import PermissionDenied
from app.core.tenancy import TenantContext


class Role(StrEnum):
    ORG_ADMIN = "org_admin"
    PROJECT_MANAGER = "project_manager"
    REVIEWER = "reviewer"
    OPERATOR = "operator"
    VIEWER = "viewer"


class Permission(StrEnum):
    """One per row of the MVP permission matrix."""

    MEMBERS_MANAGE = "members.manage"  # Manage members and org settings
    SITE_WRITE = "site.write"  # Create/edit sites
    PROJECT_WRITE = "project.write"  # Create/edit projects, buildings, surveys
    LOAD_WRITE = "load.write"  # Create/edit loads (incl. origin), weighbridge records
    INSPECTION_WRITE = "inspection.write"  # Create inspections, upload media, start model runs
    REVIEW_SUBMIT = "review.submit"  # Submit human reviews
    INVENTORY_WRITE = "inventory.write"  # Create/edit/confirm component inventory items
    PASSPORT_ISSUE = "passport.issue"  # Issue / revoke material passports
    ORG_READ = "org.read"  # View everything in the org, reports, audit
    TRAINING_EXPORT = "training.export"  # Export training data


_OPERATOR = frozenset({Permission.LOAD_WRITE, Permission.INSPECTION_WRITE, Permission.ORG_READ})
_REVIEWER = _OPERATOR | {Permission.REVIEW_SUBMIT, Permission.INVENTORY_WRITE}
_PROJECT_MANAGER = _REVIEWER | {
    Permission.SITE_WRITE,
    Permission.PROJECT_WRITE,
    Permission.PASSPORT_ISSUE,
}

ROLE_PERMISSIONS: dict[Role, frozenset[Permission]] = {
    Role.ORG_ADMIN: frozenset(Permission),
    Role.PROJECT_MANAGER: frozenset(_PROJECT_MANAGER),
    Role.REVIEWER: frozenset(_REVIEWER),
    Role.OPERATOR: _OPERATOR,
    Role.VIEWER: frozenset({Permission.ORG_READ}),
}


def has_permission(role: str, permission: Permission) -> bool:
    try:
        return permission in ROLE_PERMISSIONS[Role(role)]
    except ValueError:
        return False  # unknown role: no access


def authorize(ctx: TenantContext, permission: Permission) -> None:
    """Service-boundary check: the context's role must grant ``permission``.

    Routes already check through ``require``; services check again so that a
    call from any other path (CLI, worker, another service) cannot skip it.
    Fails closed when the context carries no role.
    """
    if ctx.role is None or not has_permission(ctx.role, permission):
        raise PermissionDenied("Your role does not allow this action.")
