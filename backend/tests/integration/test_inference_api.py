"""Model runs, predictions and reviews over HTTP, as ``core_app`` (Task 08).

All inference here is a test fake. The API only enqueues; the test drives the
inference worker through the ``rig`` and reads the results back over HTTP.
"""

from __future__ import annotations

import urllib.request
import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.db import Database
from tests.integration.authkit import add_member, login, problem
from tests.integration.inferencekit import Rig
from tests.integration.mediakit import Tenant

pytestmark = pytest.mark.integration


def base(org: uuid.UUID) -> str:
    return f"/api/v1/orgs/{org}"


async def _finished_run(
    rig: Rig, api: TestClient, a: Tenant, count: int = 2
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    insp = a.domain.load_inspection
    await rig.images(a, count, insp)
    assert login(api, a.admin.email).status_code == 200
    r = api.post(
        f"{base(a.org.id)}/model-runs",
        json={"inspection_id": str(insp)},
        headers={"Idempotency-Key": str(uuid.uuid4())},
    )
    assert r.status_code == 202, r.text
    run = r.json()
    await rig.run_all()
    preds = api.get(f"{base(a.org.id)}/model-runs/{run['id']}/predictions?limit=100")
    assert preds.status_code == 200, preds.text
    return run, preds.json()["items"]


async def test_create_run_and_read_results(
    rig: Rig, media_api: TestClient, two_orgs: tuple[Tenant, Tenant]
) -> None:
    a, _ = two_orgs
    run, preds = await _finished_run(rig, media_api, a)
    assert run["status"] == "queued"
    assert run["source"] == "live"
    assert run["progress"]["total"] == 2

    got = media_api.get(f"{base(a.org.id)}/model-runs/{run['id']}").json()
    assert got["status"] == "succeeded"
    assert got["model"]["name"] == "core-seg-e2-seed123-repro"

    inputs = media_api.get(f"{base(a.org.id)}/model-runs/{run['id']}/inputs").json()["items"]
    assert len(inputs) == 2
    assert {i["status"] for i in inputs} == {"succeeded"}
    assert all(i["rendition"]["preprocessing_version"] == "core-preview-1" for i in inputs)

    assert preds
    assert {p["source"] for p in preds} == {"live"}
    assert {p["review_status"] for p in preds} == {"unreviewed"}
    region = next(p for p in preds if p["type"] == "region")
    assert region["label"]
    assert region["mask"]["format"] == "png"
    assert isinstance(region["mask"]["pixel_count"], int)
    assert region["mask"]["pixel_count"] > 0
    assert region["mask"]["extent"] is not None
    with urllib.request.urlopen(region["mask"]["url"], timeout=10) as response:  # noqa: S310, ASYNC210
        assert response.read(8) == b"\x89PNG\r\n\x1a\n"
    mask_resp = media_api.get(f"{base(a.org.id)}/predictions/{region['id']}/mask")
    assert mask_resp.status_code == 200
    assert mask_resp.headers["content-type"].startswith("image/png")
    assert mask_resp.content[:8] == b"\x89PNG\r\n\x1a\n"
    one = media_api.get(f"{base(a.org.id)}/predictions/{region['id']}")
    assert one.status_code == 200
    assert one.json()["id"] == region["id"]

    only = media_api.get(f"{base(a.org.id)}/model-runs/{run['id']}/predictions?type=composition")
    assert {p["type"] for p in only.json()["items"]} == {"composition"}


async def test_create_validation_and_idempotency(
    rig: Rig, media_api: TestClient, two_orgs: tuple[Tenant, Tenant]
) -> None:
    a, _ = two_orgs
    insp = a.domain.load_inspection
    await rig.images(a, 1, insp)
    assert login(media_api, a.admin.email).status_code == 200
    url = f"{base(a.org.id)}/model-runs"
    body = {"inspection_id": str(insp)}

    missing = media_api.post(url, json=body)  # no Idempotency-Key
    assert missing.status_code in (400, 422)
    assert problem(missing)["status"] == missing.status_code

    key = {"Idempotency-Key": str(uuid.uuid4())}
    first = media_api.post(url, json=body, headers=key)
    again = media_api.post(url, json=body, headers=key)
    assert first.status_code == again.status_code == 202
    assert first.json()["id"] == again.json()["id"]
    other = media_api.post(url, json=body | {"tasks": ["composition"]}, headers=key)
    assert other.status_code == 409

    bad_task = media_api.post(
        url,
        json=body | {"tasks": ["instance"]},
        headers={"Idempotency-Key": str(uuid.uuid4())},
    )
    assert bad_task.status_code == 422
    unknown = media_api.post(
        url,
        json={"inspection_id": str(uuid.uuid4())},
        headers={"Idempotency-Key": str(uuid.uuid4())},
    )
    assert unknown.status_code == 404


async def test_cancel_and_retry_over_http(
    rig: Rig, media_api: TestClient, two_orgs: tuple[Tenant, Tenant]
) -> None:
    a, _ = two_orgs
    insp = a.domain.load_inspection
    await rig.images(a, 1, insp)
    assert login(media_api, a.admin.email).status_code == 200
    url = base(a.org.id)
    run = media_api.post(
        f"{url}/model-runs",
        json={"inspection_id": str(insp)},
        headers={"Idempotency-Key": str(uuid.uuid4())},
    ).json()
    early = media_api.post(
        f"{url}/model-runs/{run['id']}/retry", headers={"Idempotency-Key": str(uuid.uuid4())}
    )
    assert early.status_code == 409
    cancelled = media_api.post(f"{url}/model-runs/{run['id']}/cancel")
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "cancelled"
    assert media_api.post(f"{url}/model-runs/{run['id']}/cancel").status_code == 200
    retry = media_api.post(
        f"{url}/model-runs/{run['id']}/retry", headers={"Idempotency-Key": str(uuid.uuid4())}
    )
    assert retry.status_code == 202
    assert retry.json()["retry_of_model_run_id"] == run["id"]
    await rig.run_all()
    done = media_api.get(f"{url}/model-runs/{retry.json()['id']}").json()
    assert done["status"] == "succeeded"
    assert media_api.post(f"{url}/model-runs/{done['id']}/cancel").status_code == 409


async def test_cross_tenant_access_is_not_found(
    rig: Rig,
    media_api: TestClient,
    two_orgs: tuple[Tenant, Tenant],
    app_db: Database,
    media_settings: Settings,
) -> None:
    a, b = two_orgs
    run, preds = await _finished_run(rig, media_api, a, 1)
    assert login(media_api, b.admin.email).status_code == 200
    # b addressing its own org path with a's ids
    own = base(b.org.id)
    assert media_api.get(f"{own}/model-runs/{run['id']}").status_code == 404
    assert media_api.get(f"{own}/model-runs/{run['id']}/predictions").status_code == 404
    assert media_api.get(f"{own}/predictions/{preds[0]['id']}").status_code == 404
    assert media_api.get(f"{own}/predictions/{preds[0]['id']}/mask").status_code == 404
    assert media_api.post(f"{own}/model-runs/{run['id']}/cancel").status_code == 404
    assert (
        media_api.post(
            f"{own}/predictions/{preds[0]['id']}/reviews", json={"decision": "accepted"}
        ).status_code
        == 404
    )
    assert (
        media_api.post(
            f"{own}/model-runs",
            json={"inspection_id": str(a.domain.load_inspection)},
            headers={"Idempotency-Key": str(uuid.uuid4())},
        ).status_code
        == 404
    )
    # and a's path is closed to b outright
    assert media_api.get(f"{base(a.org.id)}/model-runs/{run['id']}").status_code in (403, 404)
    assert media_api.get(f"{base(a.org.id)}/predictions/{preds[0]['id']}/mask").status_code in (
        403,
        404,
    )
    assert media_api.get(f"{own}/model-runs").json()["items"] == []


async def test_permissions(
    rig: Rig,
    media_api: TestClient,
    two_orgs: tuple[Tenant, Tenant],
    app_db: Database,
    media_settings: Settings,
) -> None:
    a, _ = two_orgs
    run, preds = await _finished_run(rig, media_api, a, 1)
    url = base(a.org.id)
    pid = preds[0]["id"]
    new = {"Idempotency-Key": str(uuid.uuid4())}
    body = {"inspection_id": str(a.domain.load_inspection)}

    viewer = await add_member(app_db, media_settings, a.org, "viewer")
    assert login(media_api, viewer.email).status_code == 200
    assert media_api.get(f"{url}/model-runs/{run['id']}").status_code == 200
    assert media_api.get(f"{url}/predictions/{pid}").status_code == 200
    assert media_api.post(f"{url}/model-runs", json=body, headers=new).status_code == 403
    assert media_api.post(f"{url}/model-runs/{run['id']}/cancel").status_code == 403
    assert (
        media_api.post(
            f"{url}/predictions/{pid}/reviews", json={"decision": "accepted"}
        ).status_code
        == 403
    )

    operator = await add_member(app_db, media_settings, a.org, "operator")
    assert login(media_api, operator.email).status_code == 200
    assert media_api.post(f"{url}/model-runs", json=body, headers=new).status_code == 202
    assert (
        media_api.post(
            f"{url}/predictions/{pid}/reviews", json={"decision": "accepted"}
        ).status_code
        == 403
    )

    reviewer = await add_member(app_db, media_settings, a.org, "reviewer")
    assert login(media_api, reviewer.email).status_code == 200
    assert (
        media_api.post(
            f"{url}/predictions/{pid}/reviews", json={"decision": "accepted"}
        ).status_code
        == 201
    )


async def test_reviews_keep_history_and_the_latest_is_current(
    rig: Rig, media_api: TestClient, two_orgs: tuple[Tenant, Tenant]
) -> None:
    a, _ = two_orgs
    run, preds = await _finished_run(rig, media_api, a, 1)
    url = base(a.org.id)
    region = next(p for p in preds if p["type"] == "region")
    composition = next(p for p in preds if p["type"] == "composition")
    pid = region["id"]

    accepted = media_api.post(f"{url}/predictions/{pid}/reviews", json={"decision": "accepted"})
    assert accepted.status_code == 201
    assert accepted.json()["decision"] == "accepted"
    assert media_api.get(f"{url}/predictions/{pid}").json()["review_status"] == "accepted"

    new_label = "plastic_rigid" if region["label"] != "plastic_rigid" else "metal_ferrous"
    corrected = media_api.post(
        f"{url}/predictions/{pid}/reviews",
        json={"decision": "corrected", "corrected_label": new_label, "comment": "wrong class"},
    )
    assert corrected.status_code == 201, corrected.text
    assert corrected.json()["corrected_label"] == new_label

    geometry = media_api.post(
        f"{url}/predictions/{pid}/reviews",
        json={
            "decision": "corrected",
            "corrected_geometry": {"polygons": [[[0.1, 0.1], [0.6, 0.1], [0.6, 0.6]]]},
        },
    )
    assert geometry.status_code == 201, geometry.text
    wrong_geometry = media_api.post(
        f"{url}/predictions/{pid}/reviews",
        json={
            "decision": "corrected",
            "corrected_geometry": {"bbox": {"x": 0, "y": 0, "w": 0.5, "h": 0.5}},
        },
    )
    assert wrong_geometry.status_code == 422  # a region needs polygons

    unknown_label = media_api.post(
        f"{url}/predictions/{pid}/reviews",
        json={"decision": "corrected", "corrected_label": "unobtainium"},
    )
    assert unknown_label.status_code == 422
    empty = media_api.post(f"{url}/predictions/{pid}/reviews", json={"decision": "corrected"})
    assert empty.status_code == 422

    uncertain = media_api.post(
        f"{url}/predictions/{pid}/reviews",
        json={"decision": "uncertain", "comment": "obscured by dust"},
    )
    assert uncertain.status_code == 201, uncertain.text
    assert uncertain.json()["decision"] == "uncertain"
    assert media_api.get(f"{url}/predictions/{pid}").json()["review_status"] == "uncertain"

    rejected = media_api.post(
        f"{url}/predictions/{pid}/reviews", json={"decision": "rejected", "comment": "not there"}
    )
    assert rejected.status_code == 201
    current = media_api.get(f"{url}/predictions/{pid}").json()
    assert current["review_status"] == "rejected"
    assert current["current_review"]["id"] == rejected.json()["id"]
    # the prediction itself is unchanged by any of this
    assert current["label"] == region["label"]
    assert current["polygons"] == region["polygons"]

    history = media_api.get(f"{url}/predictions/{pid}/reviews").json()["items"]
    assert len(history) == 5
    assert {h["decision"] for h in history} == {"accepted", "corrected", "uncertain", "rejected"}
    assert media_api.get(f"{url}/model-runs/{run['id']}/predictions?limit=100").status_code == 200

    # A composition is reviewed with components.
    comp = media_api.post(
        f"{url}/predictions/{composition['id']}/reviews",
        json={
            "decision": "corrected",
            "corrected_geometry": {"components": [{"label": "concrete", "fraction": 0.6}]},
        },
    )
    assert comp.status_code == 201, comp.text


async def test_added_detection_on_media_without_a_prediction(
    rig: Rig, media_api: TestClient, two_orgs: tuple[Tenant, Tenant]
) -> None:
    a, _ = two_orgs
    insp = a.domain.load_inspection
    (image,) = await rig.images(a, 1, insp)  # no model run at all
    assert login(media_api, a.admin.email).status_code == 200
    url = base(a.org.id)
    added = media_api.post(
        f"{url}/media/{image}/reviews",
        json={
            "type": "region",
            "label": "gypsum_plasterboard",
            "geometry": {"polygons": [[[0.0, 0.0], [0.5, 0.0], [0.5, 0.5]]]},
            "comment": "missed by the model",
        },
    )
    assert added.status_code == 201, added.text
    body = added.json()
    assert body["decision"] == "added"
    assert body["prediction_id"] is None
    assert body["type"] == "region"
    assert body["taxonomy_id"]
    assert media_api.get(f"{url}/media/{image}/reviews").json()["items"][0]["id"] == body["id"]

    bad_label = media_api.post(
        f"{url}/media/{image}/reviews",
        json={
            "type": "region",
            "label": "door",  # a component label, not a material
            "geometry": {"polygons": [[[0.0, 0.0], [0.5, 0.0], [0.5, 0.5]]]},
        },
    )
    assert bad_label.status_code == 422
    mismatch = media_api.post(
        f"{url}/media/{image}/reviews",
        json={
            "type": "instance",
            "label": "gypsum_plasterboard",
            "geometry": {"bbox": {"x": 0.7, "y": 0, "w": 0.5, "h": 0.2}},
        },
    )
    assert mismatch.status_code == 422  # box leaves the image
    assert (
        media_api.post(
            f"{url}/media/{uuid.uuid4()}/reviews",
            json={
                "type": "region",
                "label": "gypsum_plasterboard",
                "geometry": {"polygons": [[[0, 0], [1, 0], [1, 1]]]},
            },
        ).status_code
        == 404
    )
