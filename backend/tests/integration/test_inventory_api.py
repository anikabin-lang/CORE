"""Component inventory over HTTP, as ``core_app`` (Task 09, D-028): permissions,
RFC 9457 errors, cross-organisation 404s and survey completion."""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.db import Database
from tests.integration.authkit import add_member, login, problem
from tests.integration.inferencekit import Rig
from tests.integration.inventorykit import detections
from tests.integration.mediakit import Tenant

pytestmark = pytest.mark.integration


def base(org: uuid.UUID) -> str:
    return f"/api/v1/orgs/{org}"


async def test_inventory_flow_over_http(
    rig: Rig, media_api: TestClient, two_orgs: tuple[Tenant, Tenant]
) -> None:
    a, _ = two_orgs
    d = await detections(rig, a)
    url, survey = base(a.org.id), d.survey
    pred, other, *_ = d.predictions
    assert login(media_api, a.admin.email).status_code == 200

    # An unreviewed detection is refused with a problem document.
    refused = media_api.post(
        f"{url}/surveys/{survey}/inventory-items",
        json={"source": "reviewed_detection", "prediction_id": str(pred.id)},
    )
    assert refused.status_code == 422
    assert problem(refused)["code"] == "detection_not_reviewed"

    await d.review(pred.id, "accepted")
    created = media_api.post(
        f"{url}/surveys/{survey}/inventory-items",
        json={
            "source": "reviewed_detection",
            "prediction_id": str(pred.id),
            "condition": "good",
            "quantity": "2",
            "level": "Ground",
            "media_asset_ids": [str(m) for m in d.media if m != pred.media_asset_id][:1],
        },
    )
    assert created.status_code == 201, created.text
    item = created.json()
    assert item["status"] == "draft"
    assert item["category_basis"] == "ai_reviewed"
    assert item["taxonomy_id"] == "component-categories"
    assert item["evidence_count"] == 2
    assert item["quantity"] == "2.00"

    # The client cannot choose ownership, the category of a detection, or unknown fields.
    for bad in (
        {"source": "reviewed_detection", "prediction_id": str(other.id), "category": "door"},
        {"source": "manual", "category": "door", "organization_id": str(uuid.uuid4())},
        {"source": "manual"},
        {"source": "reviewed_detection"},
    ):
        assert (
            media_api.post(f"{url}/surveys/{survey}/inventory-items", json=bad).status_code == 422
        )

    got = media_api.get(f"{url}/inventory-items/{item['id']}").json()
    assert len(got["evidence"]) == 2
    listed = media_api.get(f"{url}/surveys/{survey}/inventory-items?status=draft").json()
    assert [i["id"] for i in listed["items"]] == [item["id"]]
    assert (
        media_api.get(f"{url}/surveys/{survey}/inventory-items?status=confirmed").json()["items"]
        == []
    )

    patched = media_api.patch(
        f"{url}/inventory-items/{item['id']}",
        json={"condition": "poor", "width_mm": "800.5", "dimension_basis": "estimated"},
    )
    assert patched.status_code == 200
    assert patched.json()["condition"] == "poor"
    assert media_api.patch(f"{url}/inventory-items/{item['id']}", json={}).status_code == 422
    assert (
        media_api.patch(f"{url}/inventory-items/{item['id']}", json={"width_mm": None}).status_code
        == 422
    )

    photo = next(m for m in d.media if str(m) not in {e["media_asset_id"] for e in got["evidence"]})
    more = media_api.post(
        f"{url}/inventory-items/{item['id']}/evidence", json={"media_asset_id": str(photo)}
    )
    assert more.status_code == 201
    assert more.json()["evidence_count"] == 3
    dup = media_api.post(
        f"{url}/inventory-items/{item['id']}/evidence", json={"media_asset_id": str(photo)}
    )
    assert dup.status_code == 409
    assert problem(dup)["code"] == "evidence_already_linked"

    # A draft blocks completing the survey; confirming releases it.
    complete = {"status": "completed"}
    blocked = media_api.patch(f"{url}/surveys/{survey}", json=complete)
    assert blocked.status_code == 409
    assert problem(blocked)["code"] == "survey_has_draft_inventory"
    confirmed = media_api.post(f"{url}/inventory-items/{item['id']}/confirm")
    assert confirmed.status_code == 200
    assert confirmed.json()["status"] == "confirmed"
    assert media_api.post(f"{url}/inventory-items/{item['id']}/confirm").status_code == 409
    assert media_api.patch(f"{url}/surveys/{survey}", json=complete).status_code == 200

    frozen = media_api.post(
        f"{url}/surveys/{survey}/inventory-items", json={"source": "manual", "category": "door"}
    )
    assert frozen.status_code == 409
    assert problem(frozen)["code"] == "survey_completed"


async def test_withdraw_over_http(
    rig: Rig, media_api: TestClient, two_orgs: tuple[Tenant, Tenant]
) -> None:
    a, _ = two_orgs
    d = await detections(rig, a, photos=3)
    url = base(a.org.id)
    assert login(media_api, a.admin.email).status_code == 200
    item = media_api.post(
        f"{url}/surveys/{d.survey}/inventory-items", json={"source": "manual", "category": "door"}
    ).json()
    assert (
        media_api.post(f"{url}/inventory-items/{item['id']}/withdraw", json={}).status_code == 422
    )
    gone = media_api.post(
        f"{url}/inventory-items/{item['id']}/withdraw", json={"reason": "not there"}
    )
    assert gone.status_code == 200
    assert gone.json()["status"] == "withdrawn"
    assert media_api.post(f"{url}/inventory-items/{item['id']}/confirm").status_code == 409
    # a withdrawn item does not block completing the survey
    assert (
        media_api.patch(f"{url}/surveys/{d.survey}", json={"status": "completed"}).status_code
        == 200
    )


async def test_permissions_and_tenant_isolation(
    rig: Rig,
    media_api: TestClient,
    two_orgs: tuple[Tenant, Tenant],
    app_db: Database,
    media_settings: Settings,
) -> None:
    a, b = two_orgs
    d = await detections(rig, a, photos=3)
    url = base(a.org.id)
    manual = {"source": "manual", "category": "door"}
    assert login(media_api, a.admin.email).status_code == 200
    item = media_api.post(f"{url}/surveys/{d.survey}/inventory-items", json=manual).json()
    item_url = f"{url}/inventory-items/{item['id']}"

    for role, may_write in (("viewer", False), ("operator", False), ("reviewer", True)):
        member = await add_member(app_db, media_settings, a.org, role)
        assert login(media_api, member.email).status_code == 200
        assert media_api.get(item_url).status_code == 200  # everyone in the org reads
        assert media_api.get(f"{url}/surveys/{d.survey}/inventory-items").status_code == 200
        writes = [
            media_api.post(f"{url}/surveys/{d.survey}/inventory-items", json=manual),
            media_api.patch(item_url, json={"condition": "fair"}),
            media_api.post(f"{item_url}/confirm"),
            media_api.post(f"{item_url}/withdraw", json={"reason": "x"}),
            media_api.post(f"{item_url}/evidence", json={"media_asset_id": str(d.media[0])}),
        ]
        codes = [r.status_code for r in writes]
        if may_write:
            assert 403 not in codes, role
        else:
            assert codes == [403] * 5, role

    # Another organisation: its own path with a's ids is 404; a's path is not its to use.
    assert login(media_api, b.admin.email).status_code == 200
    own = base(b.org.id)
    assert media_api.get(f"{own}/inventory-items/{item['id']}").status_code == 404
    assert media_api.get(f"{own}/surveys/{d.survey}/inventory-items").status_code == 404
    assert (
        media_api.post(f"{own}/surveys/{d.survey}/inventory-items", json=manual).status_code == 404
    )
    assert (
        media_api.patch(
            f"{own}/inventory-items/{item['id']}", json={"condition": "poor"}
        ).status_code
        == 404
    )
    assert media_api.post(f"{own}/inventory-items/{item['id']}/confirm").status_code == 404
    assert media_api.get(item_url).status_code in (403, 404)
