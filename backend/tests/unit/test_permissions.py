"""The role x permission matrix, copied by hand from AUTH_AND_ACCESS_CONTROL.md §3.

The expected table is written out here, not derived from the module under
test, so a change to either side shows up as a failure.
"""

from __future__ import annotations

import pytest

from app.modules.identity.permissions import Permission, Role, has_permission

ROLES = ["org_admin", "project_manager", "reviewer", "operator", "viewer"]

# action (doc row)                                 admin  pm   rev  op   viewer
DOC_MATRIX = {
    "members.manage":   ("Manage members and org settings",            "Y", "-", "-", "-", "-"),
    "site.write":       ("Create/edit sites",                          "Y", "Y", "-", "-", "-"),
    "project.write":    ("Create/edit projects, buildings, surveys",   "Y", "Y", "-", "-", "-"),
    "load.write":       ("Create/edit loads, weighbridge records",     "Y", "Y", "Y", "Y", "-"),
    "inspection.write": ("Create inspections, upload media, runs",     "Y", "Y", "Y", "Y", "-"),
    "review.submit":    ("Submit human reviews",                       "Y", "Y", "Y", "-", "-"),
    "inventory.write":  ("Create/edit/confirm component inventory",    "Y", "Y", "Y", "-", "-"),
    "passport.issue":   ("Issue / revoke material passports",          "Y", "Y", "-", "-", "-"),
    "org.read":         ("View everything in the org, reports, audit", "Y", "Y", "Y", "Y", "Y"),
    "training.export":  ("Export training data",                       "Y", "-", "-", "-", "-"),
}  # fmt: skip

CELLS = [
    (permission, role, row[1 + i] == "Y")
    for permission, row in DOC_MATRIX.items()
    for i, role in enumerate(ROLES)
]


def test_matrix_covers_every_permission_and_role() -> None:
    assert set(DOC_MATRIX) == {p.value for p in Permission}
    assert set(ROLES) == {r.value for r in Role}
    assert len(CELLS) == 50


@pytest.mark.parametrize(("permission", "role", "allowed"), CELLS)
def test_cell(permission: str, role: str, allowed: bool) -> None:
    assert has_permission(role, Permission(permission)) is allowed


@pytest.mark.parametrize("role", ["", "owner", "ORG_ADMIN", "platform_admin"])
def test_unknown_roles_get_nothing(role: str) -> None:
    assert not any(has_permission(role, p) for p in Permission)
