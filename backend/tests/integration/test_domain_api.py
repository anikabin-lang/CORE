"""The Task 05 API through HTTP as ``core_app``: both workflows, lifecycle,
tenant isolation (404 on every route), the role x endpoint matrix, audit
and the service-boundary permission checks."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import httpx2
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.core.config import Settings
from app.core.db import Database
from app.core.errors import Conflict, NotFound, PermissionDenied, ValidationFailed
from app.core.tenancy import TenantContext, tenant_session
from app.modules.identity.permissions import Role
from app.modules.inspections.service import InspectionsService, MediaRegistration
from app.modules.places.schemas import SiteCreate
from app.modules.places.service import PlacesService
from tests.integration.authkit import Member, Org, add_member, create_org, csrf, login, problem
from tests.integration.domainkit import Domain, admin_ctx, seed_domain

pytestmark = pytest.mark.integration

ROLES = ["org_admin", "project_manager", "reviewer", "operator", "viewer"]
NOW = datetime.now(UTC)


def base(org: uuid.UUID) -> str:
    return f"/api/v1/orgs/{org}"


async def org_with_admin(
    db: Database, settings: Settings, label: str = "org"
) -> tuple[Org, Member]:
    org = await create_org(db, label)
    admin = await add_member(db, settings, org, "org_admin")
    return org, admin


def created(r: httpx2.Response) -> dict[str, Any]:
    assert r.status_code == 201, r.text
    body: dict[str, Any] = r.json()
    return body


# ----------------------------------------------------------------- workflows


async def test_pre_demolition_workflow(
    api: TestClient, app_db: Database, auth_settings: Settings
) -> None:
    org, admin = await org_with_admin(app_db, auth_settings)
    assert login(api, admin.email).status_code == 200
    b = base(org.id)

    site = created(
        api.post(
            f"{b}/sites",
            json={
                "name": "Tower site",
                "kind": "demolition_site",
                "latitude": "28.6139",
                "longitude": "77.209",
            },
        )
    )
    project = created(api.post(f"{b}/projects", json={"site_id": site["id"], "name": "Tower"}))
    assert project["status"] == "planned"
    building = created(
        api.post(
            f"{b}/projects/{project['id']}/buildings",
            json={
                "name": "Block A",
                "address_or_reference": "Plot 7",
                "use_type": "residential",
                "storeys": 8,
                "year_built": 1984,
                "gross_floor_area_m2": "5400.50",
            },
        )
    )
    assert (building["site_id"], building["gross_floor_area_m2"]) == (site["id"], "5400.50")
    survey = created(
        api.post(
            f"{b}/buildings/{building['id']}/surveys",
            json={"surveyor_user_id": str(admin.user_id), "started_on": "2026-12-01"},
        )
    )
    assert (survey["status"], survey["project_id"], survey["site_id"]) == (
        "draft",
        project["id"],
        site["id"],
    )

    # Several inspections of one survey (floors, revisits); the first starts it.
    floors = [
        created(api.post(f"{b}/surveys/{survey['id']}/inspections", json={"level": level}))
        for level in ("Ground", "First", "Roof")
    ]
    assert all(i["context"] == "pre_demolition" and i["survey_id"] == survey["id"] for i in floors)
    assert api.get(f"{b}/surveys/{survey['id']}").json()["status"] == "in_progress"
    listed = api.get(f"{b}/inspections", params={"survey_id": survey["id"]}).json()
    assert {i["id"] for i in listed["items"]} == {i["id"] for i in floors}

    r = api.patch(f"{b}/inspections/{floors[0]['id']}", json={"status": "completed"})
    assert (r.status_code, r.json()["status"]) == (200, "completed")
    r = api.patch(f"{b}/surveys/{survey['id']}", json={"status": "completed"})
    assert r.status_code == 200
    assert r.json()["completed_on"]
    # A completed survey accepts no new inspections.
    r = api.post(f"{b}/surveys/{survey['id']}/inspections", json={})
    assert problem(r)["status"] == 409

    # Archived projects accept no new buildings.
    assert (
        api.patch(f"{b}/projects/{project['id']}", json={"status": "archived"}).status_code == 200
    )
    r = api.post(f"{b}/projects/{project['id']}/buildings", json={"name": "Late"})
    assert problem(r)["status"] == 409


async def test_post_demolition_workflow(
    api: TestClient, app_db: Database, auth_settings: Settings
) -> None:
    org, admin = await org_with_admin(app_db, auth_settings)
    assert login(api, admin.email).status_code == 200
    b = base(org.id)
    facility = created(api.post(f"{b}/sites", json={"name": "Yard", "kind": "recovery_facility"}))

    load = created(
        api.post(
            f"{b}/loads",
            json={
                "site_id": facility["id"],
                "reference": "WB-1001",
                "origin": {
                    "kind": "external",
                    "org_name": "Other Builders Pvt Ltd",
                    "site_address": "Plot 4, Sector 18, Noida",
                    "transport_document_no": "CH-778",
                    "vehicle_registration": "UP16 AB 1234",
                    "haulier": "Fast Haul",
                    "declared_material": "mixed concrete and brick",
                    "declared_source_activity": "demolition",
                    "declared_by": "Driver",
                },
                "weighbridge": {
                    "unit": "t",
                    "gross": "20.05",
                    "tare": "11.8",
                    "measured_at": NOW.isoformat(),
                    "ticket_reference": "T-55",
                },
            },
        )
    )
    origin = load["origin"]
    assert (origin["value_basis"], origin["kind"], origin["project_id"]) == (
        "declared",
        "external",
        None,
    )
    assert origin["recorded_by"] == str(admin.user_id)
    assert origin["recorded_at"]
    [ticket] = load["weighbridge_records"]
    assert ticket["value_basis"] == "measured"
    assert (ticket["gross_kg"], ticket["tare_kg"], ticket["net_kg"], ticket["entered_unit"]) == (
        "20050.000",
        "11800.000",
        "8250.000",
        "t",
    )

    # A correction supersedes the original; the original is unchanged.
    wb = f"{b}/loads/{load['id']}/weighbridge-records"
    fix = created(
        api.post(
            wb,
            json={
                "unit": "kg",
                "net": "8205",
                "measured_at": NOW.isoformat(),
                "supersedes_id": ticket["id"],
                "correction_reason": "tare re-weighed",
            },
        )
    )
    history = api.get(wb).json()
    assert [(r["id"], r["is_current"]) for r in history] == [
        (ticket["id"], False),
        (fix["id"], True),
    ]
    assert history[0]["net_kg"] == "8250.000"
    assert history[0]["superseded_by_id"] == fix["id"]
    # Each record is corrected at most once.
    again = {
        "unit": "kg",
        "net": "1",
        "measured_at": NOW.isoformat(),
        "supersedes_id": ticket["id"],
        "correction_reason": "again",
    }
    assert problem(api.post(wb, json=again))["status"] == 409
    # Net-only ticket.
    created(api.post(wb, json={"unit": "kg", "net": "120.5", "measured_at": NOW.isoformat()}))
    # Not in the future.
    future = (NOW + timedelta(hours=2)).isoformat()
    assert (
        problem(api.post(wb, json={"unit": "kg", "net": "1", "measured_at": future}))["status"]
        == 422
    )

    # The first inspection starts the load; an accepted load takes no more.
    inspection = created(api.post(f"{b}/loads/{load['id']}/inspections", json={}))
    assert (inspection["context"], inspection["load_id"]) == ("incoming_load", load["id"])
    assert api.get(f"{b}/loads/{load['id']}").json()["status"] == "inspecting"
    assert api.patch(f"{b}/loads/{load['id']}", json={"status": "accepted"}).status_code == 200
    assert problem(api.post(f"{b}/loads/{load['id']}/inspections", json={}))["status"] == 409
    assert (
        problem(api.patch(f"{b}/loads/{load['id']}", json={"status": "received"}))["status"] == 409
    )


async def test_own_project_origin_and_cross_org_references(
    api: TestClient, app_db: Database, auth_settings: Settings
) -> None:
    org_a, admin_a = await org_with_admin(app_db, auth_settings, "a")
    org_b, admin_b = await org_with_admin(app_db, auth_settings, "b")
    a = await seed_domain(app_db, org_a.id, admin_a.user_id)
    other = await seed_domain(app_db, org_b.id, admin_b.user_id)
    assert login(api, admin_a.email).status_code == 200
    b = base(org_a.id)

    own = created(
        api.post(
            f"{b}/loads",
            json={
                "site_id": str(a.facility),
                "reference": "OWN-1",
                "origin": {"kind": "own_project", "project_id": str(a.project)},
            },
        )
    )
    assert own["origin"]["project_id"] == str(a.project)

    # IDs of another organisation in the body: rejected as unknown (422), never stored.
    cases: list[tuple[str, dict[str, Any], str]] = [
        ("/projects", {"site_id": str(other.site), "name": "x"}, "site_id"),
        ("/loads", {"site_id": str(other.facility), "reference": "X-1"}, "site_id"),
        (
            "/loads",
            {
                "site_id": str(a.facility),
                "reference": "X-2",
                "origin": {"kind": "own_project", "project_id": str(other.project)},
            },
            "origin.project_id",
        ),
        (
            f"/buildings/{a.building}/surveys",
            {"surveyor_user_id": str(admin_b.user_id)},
            "surveyor_user_id",
        ),
        (
            f"/loads/{a.load}/weighbridge-records",
            {
                "unit": "kg",
                "net": "1",
                "measured_at": NOW.isoformat(),
                "supersedes_id": str(other.weighbridge),
                "correction_reason": "x",
            },
            "supersedes_id",
        ),
    ]
    for path, body, field in cases:
        r = api.post(f"{b}{path}", json=body)
        body_out = problem(r)
        assert body_out["status"] == 422, (path, r.text)
        assert body_out["errors"][0]["field"] == field
    async with tenant_session(app_db, TenantContext(org_a.id)) as s:
        refs = set((await s.execute(text("SELECT reference FROM core.incoming_load"))).scalars())
    assert not refs & {"X-1", "X-2"}

    # Duplicate reference in the same organisation.
    r = api.post(f"{b}/loads", json={"site_id": str(a.facility), "reference": "OWN-1"})
    assert problem(r)["status"] == 409


# -------------------------------------------------------- tenant isolation (404)


def id_routes(d: Domain) -> list[tuple[str, str, dict[str, Any] | None]]:
    """Every route that takes an id of the organisation's data."""
    now = NOW.isoformat()
    return [
        ("GET", f"/sites/{d.site}", None),
        ("GET", f"/projects/{d.project}", None),
        ("PATCH", f"/projects/{d.project}", {"status": "active"}),
        ("GET", f"/projects/{d.project}/buildings", None),
        ("POST", f"/projects/{d.project}/buildings", {"name": "x"}),
        ("GET", f"/buildings/{d.building}", None),
        ("GET", f"/buildings/{d.building}/surveys", None),
        ("POST", f"/buildings/{d.building}/surveys", {}),
        ("GET", f"/surveys/{d.survey}", None),
        ("PATCH", f"/surveys/{d.survey}", {"status": "completed"}),
        ("POST", f"/surveys/{d.survey}/inspections", {}),
        ("GET", f"/loads/{d.load}", None),
        ("PATCH", f"/loads/{d.load}", {"status": "accepted"}),
        ("GET", f"/loads/{d.load}/weighbridge-records", None),
        (
            "POST",
            f"/loads/{d.load}/weighbridge-records",
            {"unit": "kg", "net": "1", "measured_at": now},
        ),
        ("POST", f"/loads/{d.load}/inspections", {}),
        ("GET", f"/inspections/{d.load_inspection}", None),
        ("PATCH", f"/inspections/{d.load_inspection}", {"status": "completed"}),
        ("GET", f"/media/{d.media}", None),
    ]


async def test_another_organisations_records_are_not_found(
    api: TestClient, app_db: Database, auth_settings: Settings
) -> None:
    org_a, admin_a = await org_with_admin(app_db, auth_settings, "a")
    org_b, admin_b = await org_with_admin(app_db, auth_settings, "b")
    a = await seed_domain(app_db, org_a.id, admin_a.user_id)
    await seed_domain(app_db, org_b.id, admin_b.user_id)
    assert login(api, admin_b.email).status_code == 200

    for method, path, body in id_routes(a):
        # A's ids under B's own path: not found (B is an admin there).
        r = api.request(method, f"{base(org_b.id)}{path}", json=body)
        assert r.status_code == 404, (method, path, r.text)
        # A's path: B is not a member of A.
        r = api.request(method, f"{base(org_a.id)}{path}", json=body)
        assert r.status_code == 404, (method, path, r.text)

    # Lists and filters by A's ids show nothing from A.
    for path, params in (
        ("/sites", {}),
        ("/projects", {"site_id": str(a.site)}),
        ("/loads", {"site_id": str(a.facility)}),
        ("/inspections", {"load_id": str(a.load)}),
        ("/inspections", {"survey_id": str(a.survey)}),
        ("/media", {"inspection_id": str(a.load_inspection)}),
        ("/media", {"load_id": str(a.load)}),
    ):
        items = api.get(f"{base(org_b.id)}{path}", params=params).json()["items"]
        assert all(i["id"] not in {str(v) for v in vars(a).values()} for i in items), path

    # Nothing of A changed.
    async with tenant_session(app_db, TenantContext(org_a.id)) as s:
        statuses = (
            await s.execute(
                text(
                    "SELECT (SELECT status FROM core.project WHERE id = :p), "
                    "(SELECT status FROM core.incoming_load WHERE id = :l), "
                    "(SELECT count(*) FROM core.weighbridge_record WHERE incoming_load_id = :l)"
                ),
                {"p": a.project, "l": a.load},
            )
        ).one()
    assert tuple(statuses) == ("planned", "inspecting", 1)


# ------------------------------------------------------ role x endpoint matrix

Call = Callable[[TestClient, str, Domain], httpx2.Response]


def _get(path: Callable[[Domain], str]) -> Call:
    return lambda c, b, d: c.get(f"{b}{path(d)}")


WRITE = {"org_admin", "project_manager"}
FIELD = {"org_admin", "project_manager", "reviewer", "operator"}
ENDPOINTS: dict[str, tuple[Call, set[str], int]] = {
    "POST sites": (
        lambda c, b, d: c.post(f"{b}/sites", json={"name": "S", "kind": "other"}),
        WRITE,
        201,
    ),
    "POST projects": (
        lambda c, b, d: c.post(f"{b}/projects", json={"site_id": str(d.site), "name": "P"}),
        WRITE,
        201,
    ),
    "PATCH project": (
        lambda c, b, d: c.patch(f"{b}/projects/{d.project}", json={"status": "active"}),
        WRITE,
        200,
    ),
    "POST buildings": (
        lambda c, b, d: c.post(f"{b}/projects/{d.project}/buildings", json={"name": "B"}),
        WRITE,
        201,
    ),
    "POST surveys": (
        lambda c, b, d: c.post(f"{b}/buildings/{d.building}/surveys", json={}),
        WRITE,
        201,
    ),
    "PATCH survey": (
        lambda c, b, d: c.patch(f"{b}/surveys/{d.survey}", json={"status": "completed"}),
        WRITE,
        200,
    ),
    "POST loads": (
        lambda c, b, d: c.post(
            f"{b}/loads", json={"site_id": str(d.facility), "reference": uuid.uuid4().hex[:12]}
        ),
        FIELD,
        201,
    ),
    "PATCH load": (
        lambda c, b, d: c.patch(f"{b}/loads/{d.load}", json={"status": "reviewed"}),
        FIELD,
        200,
    ),
    "POST weighbridge": (
        lambda c, b, d: c.post(
            f"{b}/loads/{d.load}/weighbridge-records",
            json={"unit": "kg", "net": "10", "measured_at": NOW.isoformat()},
        ),
        FIELD,
        201,
    ),
    "POST survey inspection": (
        lambda c, b, d: c.post(f"{b}/surveys/{d.survey}/inspections", json={}),
        FIELD,
        201,
    ),
    "POST load inspection": (
        lambda c, b, d: c.post(f"{b}/loads/{d.load}/inspections", json={}),
        FIELD,
        201,
    ),
    "PATCH inspection": (
        lambda c, b, d: c.patch(
            f"{b}/inspections/{d.load_inspection}", json={"status": "void", "void_reason": "dup"}
        ),
        FIELD,
        200,
    ),
    **{
        f"GET {name}": (
            _get(path),
            set(ROLES),
            200,
        )
        for name, path in {
            "sites": lambda d: "/sites",
            "site": lambda d: f"/sites/{d.site}",
            "projects": lambda d: "/projects",
            "project": lambda d: f"/projects/{d.project}",
            "buildings": lambda d: f"/projects/{d.project}/buildings",
            "building": lambda d: f"/buildings/{d.building}",
            "surveys": lambda d: f"/buildings/{d.building}/surveys",
            "survey": lambda d: f"/surveys/{d.survey}",
            "loads": lambda d: "/loads",
            "load": lambda d: f"/loads/{d.load}",
            "weighbridge": lambda d: f"/loads/{d.load}/weighbridge-records",
            "inspections": lambda d: "/inspections",
            "inspection": lambda d: f"/inspections/{d.load_inspection}",
            "media list": lambda d: f"/media?inspection_id={d.load_inspection}",
            "media": lambda d: f"/media/{d.media}",
        }.items()
    },
}


@pytest.fixture
async def seeded(app_db: Database, auth_settings: Settings) -> tuple[Org, Domain]:
    org, admin = await org_with_admin(app_db, auth_settings)
    return org, await seed_domain(app_db, org.id, admin.user_id)


@pytest.mark.parametrize("role", ROLES)
async def test_role_endpoint_matrix(
    api: TestClient,
    app_db: Database,
    auth_settings: Settings,
    seeded: tuple[Org, Domain],
    role: str,
) -> None:
    """One sign-in per role; every endpoint in turn (fresh data where it matters)."""
    org, _ = seeded
    caller = await add_member(app_db, auth_settings, org, role)
    assert login(api, caller.email).status_code == 200
    admin = await add_member(app_db, auth_settings, org, "org_admin")
    for name, (call, allowed, success) in ENDPOINTS.items():
        d = await seed_domain(app_db, org.id, admin.user_id)  # unchanged state per call
        r = call(api, base(org.id), d)
        if role in allowed:
            assert r.status_code == success, (role, name, r.text)
        else:
            assert r.status_code == 403, (role, name, r.text)
            assert problem(r)["code"] == "permission_denied"


async def test_every_endpoint_requires_authentication(
    api: TestClient, seeded: tuple[Org, Domain]
) -> None:
    org, d = seeded
    csrf(api)
    for name, (call, _, _) in ENDPOINTS.items():
        r = call(api, base(org.id), d)
        assert r.status_code == 401, name


async def test_services_check_permissions_themselves(
    app_db: Database, seeded: tuple[Org, Domain]
) -> None:
    org, d = seeded
    places, inspections = PlacesService(app_db), InspectionsService(app_db)
    for ctx in (
        TenantContext(org.id, uuid.uuid7(), Role.VIEWER),
        TenantContext(org.id, uuid.uuid7(), None),  # no role: fails closed
    ):
        with pytest.raises(PermissionDenied):
            await places.create_site(ctx, SiteCreate(name="x", kind="other"), None)
        with pytest.raises(PermissionDenied):
            await inspections.register_media(
                ctx,
                MediaRegistration(kind="image", content_type="image/jpeg", byte_size=1),
                inspection_id=d.load_inspection,
            )
    # Reading needs only a role (viewer can).
    viewer = TenantContext(org.id, uuid.uuid7(), Role.VIEWER)
    assert (await places.get_site(viewer, d.site)).id == d.site
    with pytest.raises(PermissionDenied):
        await places.get_site(TenantContext(org.id, uuid.uuid7(), None), d.site)


# ------------------------------------------------------------------ media rules


async def test_media_registration_rules(
    app_db: Database, auth_settings: Settings, seeded: tuple[Org, Domain]
) -> None:
    org, d = seeded
    admin = await add_member(app_db, auth_settings, org, "org_admin")
    ctx = admin_ctx(org.id, admin.user_id)
    svc = InspectionsService(app_db)

    def reg(
        kind: Any = "image", content_type: str = "image/jpeg", size: int = 10
    ) -> MediaRegistration:
        return MediaRegistration(kind=kind, content_type=content_type, byte_size=size)

    photo = await svc.register_media(ctx, reg(), inspection_id=d.load_inspection)
    assert (photo.status, photo.inspection_id, photo.load_id) == (
        "pending",
        d.load_inspection,
        None,
    )
    challan = await svc.register_media(ctx, reg("document"), load_id=d.load)
    assert (challan.kind, challan.load_id) == ("document", d.load)

    bad: list[tuple[MediaRegistration, dict[str, Any], type[Exception]]] = [
        (reg(), {"load_id": d.load}, ValidationFailed),  # photo straight onto a load
        (reg(), {}, ValidationFailed),  # no owner
        (reg(), {"inspection_id": d.load_inspection, "load_id": d.load}, ValidationFailed),
        (
            reg(content_type="application/zip"),
            {"inspection_id": d.load_inspection},
            ValidationFailed,
        ),
        (reg("video", "image/jpeg"), {"inspection_id": d.load_inspection}, ValidationFailed),
        (reg(size=26 * 1024 * 1024), {"inspection_id": d.load_inspection}, ValidationFailed),
        (reg(), {"inspection_id": uuid.uuid7()}, NotFound),
    ]
    for media, owner, error in bad:
        with pytest.raises(error):
            await svc.register_media(ctx, media, **owner)

    # Completed or void inspections accept no new media.
    from app.modules.inspections.schemas import InspectionStatusUpdate

    await svc.change_status(
        ctx, d.survey_inspection, InspectionStatusUpdate(status="completed"), None
    )
    with pytest.raises(Conflict):
        await svc.register_media(ctx, reg(), inspection_id=d.survey_inspection)
    await svc.change_status(
        ctx,
        d.load_inspection,
        InspectionStatusUpdate(status="void", void_reason="wrong load"),
        None,
    )
    with pytest.raises(Conflict):
        await svc.register_media(ctx, reg(), inspection_id=d.load_inspection)


async def test_inspection_status_rules(
    api: TestClient, app_db: Database, auth_settings: Settings, seeded: tuple[Org, Domain]
) -> None:
    org, d = seeded
    member = await add_member(app_db, auth_settings, org, "operator")
    assert login(api, member.email).status_code == 200
    path = f"{base(org.id)}/inspections/{d.load_inspection}"
    assert problem(api.patch(path, json={"status": "void"}))["status"] == 422  # reason needed
    assert (
        problem(api.patch(path, json={"status": "completed", "void_reason": "x"}))["status"] == 422
    )
    assert api.patch(path, json={"status": "void", "void_reason": "duplicate"}).status_code == 200
    assert problem(api.patch(path, json={"status": "completed"}))["status"] == 409
    assert problem(api.patch(path, json={"status": "open"}))["status"] == 422  # not a target


# ----------------------------------------------------------------- pagination


async def test_cursor_pagination(
    api: TestClient, app_db: Database, auth_settings: Settings
) -> None:
    org, admin = await org_with_admin(app_db, auth_settings)
    assert login(api, admin.email).status_code == 200
    b = base(org.id)
    ids = [
        created(api.post(f"{b}/sites", json={"name": f"S{i}", "kind": "other"}))["id"]
        for i in range(5)
    ]
    first = api.get(f"{b}/sites", params={"limit": 2}).json()
    second = api.get(f"{b}/sites", params={"limit": 2, "cursor": first["next_cursor"]}).json()
    third = api.get(f"{b}/sites", params={"limit": 2, "cursor": second["next_cursor"]}).json()
    seen = [i["id"] for page in (first, second, third) for i in page["items"]]
    assert seen == list(reversed(ids))  # newest first, no overlap, nothing missed
    assert third["next_cursor"] is None
    for params in ({"cursor": "not-a-cursor!"}, {"limit": 0}, {"limit": 201}, {"kind": "moon"}):
        assert problem(api.get(f"{b}/sites", params=params))["status"] == 422


# ---------------------------------------------------------------------- audit


async def test_audit_events(api: TestClient, app_db: Database, auth_settings: Settings) -> None:
    org, admin = await org_with_admin(app_db, auth_settings)
    d = await seed_domain(app_db, org.id, admin.user_id)
    async with tenant_session(app_db, TenantContext(org.id)) as s:
        rows = (
            (
                await s.execute(
                    text(
                        "SELECT action, entity_type, entity_id, actor_user_id, changes "
                        "FROM core.audit_event ORDER BY occurred_at, id"
                    )
                )
            )
            .mappings()
            .all()
        )
    events = [(r["action"], r["entity_id"]) for r in rows]
    assert events == [
        ("site.created", d.site),
        ("site.created", d.facility),
        ("project.created", d.project),
        ("building.created", d.building),
        ("survey.created", d.survey),
        ("inspection.created", d.survey_inspection),
        ("survey.status_changed", d.survey),
        ("load.created", d.load),
        ("weighbridge.recorded", d.weighbridge),
        ("inspection.created", d.load_inspection),
        ("load.status_changed", d.load),
        ("media.registered", d.media),
        ("media.registered", d.document),
    ]
    assert all(r["actor_user_id"] == admin.user_id for r in rows)
    by_action = {r["action"]: r["changes"] for r in rows}
    assert by_action["load.status_changed"] == {
        "status_from": "received",
        "status_to": "inspecting",
    }
    assert by_action["weighbridge.recorded"]["net_kg"] == "8200"
    # No free-text personal details in audit records.
    assert all(
        "contact" not in r["changes"]
        and "vehicle_registration" not in r["changes"]
        and "original_filename" not in r["changes"]
        for r in rows
    )


# ----------------------------------------------------------------- concurrency


async def test_concurrent_corrections_supersede_once(
    app_db: Database, auth_settings: Settings, seeded: tuple[Org, Domain]
) -> None:
    import asyncio

    from app.modules.loads.schemas import WeighbridgeCreate
    from app.modules.loads.service import LoadsService

    org, d = seeded
    admin = await add_member(app_db, auth_settings, org, "org_admin")
    ctx = admin_ctx(org.id, admin.user_id)
    svc = LoadsService(app_db)
    fixes = [
        WeighbridgeCreate(
            unit="kg",
            net=Decimal(8000 + i),
            measured_at=NOW,
            supersedes_id=d.weighbridge,
            correction_reason=f"fix {i}",
        )
        for i in range(5)
    ]
    results = await asyncio.gather(
        *(svc.record_weighbridge(ctx, d.load, f, None) for f in fixes), return_exceptions=True
    )
    assert sum(not isinstance(r, Exception) for r in results) == 1
    assert all(isinstance(r, Conflict) for r in results if isinstance(r, Exception))
    history = await svc.list_weighbridge(ctx, d.load)
    current = {r.id: r.is_current for r in history}
    assert len(current) == 2
    assert current.pop(d.weighbridge) is False  # the original stays, superseded
    assert list(current.values()) == [True]
