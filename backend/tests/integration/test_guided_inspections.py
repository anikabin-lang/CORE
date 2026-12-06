"""Guided project and inspection starter API tests (UX-2)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.db import Database
from tests.integration.authkit import add_member, create_org, csrf, login, problem

pytestmark = pytest.mark.integration


def _url(org: uuid.UUID) -> str:
    return f"/api/v1/orgs/{org}/guided-inspections"


async def test_before_demolition_minimal_guided_creation(
    api: TestClient, app_db: Database, auth_settings: Settings
) -> None:
    org = await create_org(app_db, "builders-one")
    admin = await add_member(app_db, auth_settings, org, "org_admin")
    assert login(api, admin.email).status_code == 200

    res = api.post(
        _url(org.id),
        json={
            "workflow_type": "before_demolition",
            "project_name": "Sector 18 Tower B",
            "location": "Noida, Uttar Pradesh",
        },
        headers={"Idempotency-Key": str(uuid.uuid4()), "X-CSRF-Token": csrf(api)},
    )
    assert res.status_code == 201, res.text
    body = res.json()
    assert body["workflow_type"] == "before_demolition"
    assert body["context"] == "pre_demolition"
    assert body["inspection"]["status"] == "open"
    assert body["building_id"] is not None
    assert body["survey_id"] is not None
    assert body["load_id"] is None

    proj = api.get(f"/api/v1/orgs/{org.id}/projects/{body['project_id']}")
    assert proj.status_code == 200
    assert proj.json()["name"] == "Sector 18 Tower B"
    assert proj.json()["status"] == "active"

    survey = api.get(f"/api/v1/orgs/{org.id}/surveys/{body['survey_id']}")
    assert survey.status_code == 200
    assert survey.json()["status"] == "in_progress"


async def test_after_demolition_guided_creation_with_optional_weighbridge(
    api: TestClient, app_db: Database, auth_settings: Settings
) -> None:
    org = await create_org(app_db, "recycler-yard")
    pm = await add_member(app_db, auth_settings, org, "project_manager")
    assert login(api, pm.email).status_code == 200

    res = api.post(
        _url(org.id),
        json={
            "workflow_type": "after_demolition",
            "project_name": "Okhla Plant Intake",
            "location": "Okhla Industrial Area, New Delhi",
            "vehicle_registration": "DL-01-AB-4321",
            "weighbridge": {
                "unit": "t",
                "net": "12.5",
                "measured_at": datetime.now(UTC).isoformat(),
                "ticket_reference": "WB-1001",
            },
        },
        headers={"Idempotency-Key": str(uuid.uuid4()), "X-CSRF-Token": csrf(api)},
    )
    assert res.status_code == 201, res.text
    body = res.json()
    assert body["workflow_type"] == "after_demolition"
    assert body["context"] == "incoming_load"
    assert body["load_id"] is not None
    assert body["weighbridge_id"] is not None
    assert body["survey_id"] is None

    load = api.get(f"/api/v1/orgs/{org.id}/loads/{body['load_id']}")
    assert load.status_code == 200
    assert load.json()["status"] == "inspecting"
    assert load.json()["origin"]["kind"] == "own_project"
    assert load.json()["origin"]["project_id"] == body["project_id"]
    assert load.json()["weighbridge_records"][0]["net_kg"] == "12500.000"


async def test_guided_idempotency_replay_and_mismatch(
    api: TestClient, app_db: Database, auth_settings: Settings
) -> None:
    org = await create_org(app_db, "idem-org")
    admin = await add_member(app_db, auth_settings, org, "org_admin")
    assert login(api, admin.email).status_code == 200

    key = str(uuid.uuid4())
    payload = {
        "workflow_type": "after_demolition",
        "project_name": "Gurgaon Site 4",
        "location": "Gurugram, Haryana",
    }
    headers = {"Idempotency-Key": key, "X-CSRF-Token": csrf(api)}
    first = api.post(_url(org.id), json=payload, headers=headers)
    second = api.post(_url(org.id), json=payload, headers=headers)
    assert first.status_code == 201
    assert second.status_code == 201
    assert first.json()["inspection_id"] == second.json()["inspection_id"]

    changed = api.post(
        _url(org.id),
        json={**payload, "project_name": "Different Name"},
        headers={"Idempotency-Key": key, "X-CSRF-Token": csrf(api)},
    )
    assert changed.status_code == 409
    assert problem(changed)["code"] == "idempotency_key_reused"


async def test_guided_existing_project_cross_org_rejected_and_rbac(
    api: TestClient, app_db: Database, auth_settings: Settings
) -> None:
    org_a = await create_org(app_db, "org-a")
    org_b = await create_org(app_db, "org-b")
    admin_a = await add_member(app_db, auth_settings, org_a, "org_admin")
    op_a = await add_member(app_db, auth_settings, org_a, "operator")
    viewer_a = await add_member(app_db, auth_settings, org_a, "viewer")
    admin_b = await add_member(app_db, auth_settings, org_b, "org_admin")

    # Seed one project in Org B and one project in Org A.
    assert login(api, admin_b.email).status_code == 200
    proj_b = api.post(
        _url(org_b.id),
        json={
            "workflow_type": "after_demolition",
            "project_name": "Org B Project",
            "location": "Mumbai",
        },
        headers={"Idempotency-Key": str(uuid.uuid4()), "X-CSRF-Token": csrf(api)},
    ).json()["project_id"]

    assert login(api, admin_a.email).status_code == 200
    proj_a = api.post(
        _url(org_a.id),
        json={
            "workflow_type": "after_demolition",
            "project_name": "Org A Project",
            "location": "Delhi",
        },
        headers={"Idempotency-Key": str(uuid.uuid4()), "X-CSRF-Token": csrf(api)},
    ).json()["project_id"]

    # Cross-org project reference is rejected (422).
    cross = api.post(
        _url(org_a.id),
        json={"workflow_type": "after_demolition", "project_id": proj_b},
        headers={"Idempotency-Key": str(uuid.uuid4()), "X-CSRF-Token": csrf(api)},
    )
    assert cross.status_code == 422

    # Operator can add an after_demolition inspection on an existing project, not create one.
    assert login(api, op_a.email).status_code == 200
    op_new_proj = api.post(
        _url(org_a.id),
        json={
            "workflow_type": "after_demolition",
            "project_name": "Denied New Proj",
            "location": "Delhi",
        },
        headers={"Idempotency-Key": str(uuid.uuid4()), "X-CSRF-Token": csrf(api)},
    )
    assert op_new_proj.status_code == 403

    op_existing_proj = api.post(
        _url(org_a.id),
        json={"workflow_type": "after_demolition", "project_id": proj_a},
        headers={"Idempotency-Key": str(uuid.uuid4()), "X-CSRF-Token": csrf(api)},
    )
    assert op_existing_proj.status_code == 201
    assert op_existing_proj.json()["project_id"] == proj_a

    # Viewer is refused (403).
    assert login(api, viewer_a.email).status_code == 200
    v_res = api.post(
        _url(org_a.id),
        json={"workflow_type": "after_demolition", "project_id": proj_a},
        headers={"Idempotency-Key": str(uuid.uuid4()), "X-CSRF-Token": csrf(api)},
    )
    assert v_res.status_code == 403
