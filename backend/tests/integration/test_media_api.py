"""Media uploads end to end, as ``core_app``, against PostgreSQL and SeaweedFS (Task 07).

Files go to storage through the signed URLs the API returns (as a browser
would); the API only signs, verifies and records.
"""

from __future__ import annotations

import asyncio
import dataclasses
import uuid
from typing import Any

import httpx2
import pytest
import structlog
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.core.config import Settings
from app.core.db import Database
from app.core.errors import Conflict, NotFound, ValidationFailed
from app.core.storage import ObjectStorage
from app.core.tenancy import TenantContext, global_session, tenant_session
from app.modules.identity.permissions import Role
from app.modules.inspections.schemas import InspectionStatusUpdate
from app.modules.inspections.service import InspectionsService
from app.modules.media.schemas import (
    MediaComplete,
    UploadFile,
    UploadInstructions,
    UploadIntentCreate,
)
from app.modules.media.service import (
    ChecksumConflict,
    MediaService,
    UploadClosed,
    UploadIncomplete,
    UploadMissingError,
    UploadRejected,
)
from tests.integration.authkit import add_member, login, problem
from tests.integration.mediakit import (
    MIB,
    PART_SIZE,
    Tenant,
    jpeg,
    mp4,
    png,
    put,
    sha,
)

pytestmark = pytest.mark.integration


def base(org: uuid.UUID) -> str:
    return f"/api/v1/orgs/{org}"


def intent(owner: dict[str, Any], *files: tuple[str, int]) -> UploadIntentCreate:
    return UploadIntentCreate(
        **owner,
        files=[UploadFile(filename="IMG_0001.jpg", content_type=t, byte_size=n) for t, n in files],
    )


def on_inspection(t: Tenant) -> dict[str, Any]:
    return {"inspection_id": t.domain.load_inspection}


async def one_jpeg(
    media: MediaService, t: Tenant, data: bytes, key: str
) -> list[UploadInstructions]:
    body = intent(on_inspection(t), ("image/jpeg", len(data)))
    return (await media.create_intents(t.ctx, body, idempotency_key=key, path="/")).items


async def jobs_for(db: Database, t: Tenant, media_id: uuid.UUID) -> list[tuple[str, str]]:
    async with tenant_session(db, t.ctx) as s:
        rows = await s.execute(
            text("SELECT kind, status FROM core.job WHERE media_asset_id = :m ORDER BY kind"),
            {"m": media_id},
        )
        return [(r.kind, r.status) for r in rows]


async def audit_actions(db: Database, t: Tenant, media_id: uuid.UUID) -> list[str]:
    async with tenant_session(db, t.ctx) as s:
        rows = await s.execute(
            text("SELECT action, changes FROM core.audit_event WHERE entity_id = :m ORDER BY id"),
            {"m": media_id},
        )
        return [r.action for r in rows]


# ------------------------------------------------------------------ over HTTP


async def test_single_upload_over_http(
    media_api: TestClient,
    app_db: Database,
    media_settings: Settings,
    two_orgs: tuple[Tenant, Tenant],
) -> None:
    a, _ = two_orgs
    operator = await add_member(app_db, media_settings, a.org, "operator")
    assert login(media_api, operator.email).status_code == 200
    data = jpeg()
    body = {
        "inspection_id": str(a.domain.load_inspection),
        "files": [
            {"filename": "IMG_0012.jpg", "content_type": "image/jpeg", "byte_size": len(data)}
        ],
    }
    with structlog.testing.capture_logs() as logs:
        r = media_api.post(
            f"{base(a.org.id)}/media/upload-intents", json=body, headers={"Idempotency-Key": "k-1"}
        )
    assert r.status_code == 201, r.text
    (item,) = r.json()["items"]
    assert item["method"] == "PUT"
    assert item["headers"] == {"Content-Type": "image/jpeg", "If-None-Match": "*"}
    media_id = uuid.UUID(item["media_asset_id"])
    # Signed for the browser-facing endpoint; the key is organisation- and asset-scoped.
    assert item["upload_url"].startswith(f"{media_settings.s3_public_endpoint_url}/")
    assert f"/orgs/{a.org.id}/media/{media_id}/original.jpg?" in item["upload_url"]
    assert "X-Amz-Signature" not in repr(logs)
    assert "IMG_0012" not in repr(logs)

    assert put(item, data) == [200]
    r = media_api.post(f"{base(a.org.id)}/media/{media_id}/complete", json={"sha256": sha(data)})
    assert r.status_code == 200, r.text
    done = r.json()
    assert (done["status"], done["processing_status"], done["sha256"]) == (
        "uploaded",
        "queued",
        sha(data),
    )
    assert httpx2.get(done["download_url"]).content == data
    assert done["thumbnail_url"] is None  # until the rendition job has run
    assert "storage_key" not in done
    assert "multipart_upload_id" not in r.text

    assert await jobs_for(app_db, a, media_id) == [
        ("media_pending_expiry", "queued"),
        ("media_rendition", "queued"),
    ]
    assert await audit_actions(app_db, a, media_id) == [
        "media.upload_intent_created",
        "media.upload_completed",
    ]
    listed = media_api.get(f"{base(a.org.id)}/media?inspection_id={a.domain.load_inspection}")
    assert media_id in {uuid.UUID(m["id"]) for m in listed.json()["items"]}


async def test_http_security(
    media_api: TestClient,
    app_db: Database,
    media_settings: Settings,
    media: MediaService,
    two_orgs: tuple[Tenant, Tenant],
) -> None:
    a, b = two_orgs
    data = jpeg()
    out = await media.create_intents(
        a.ctx, intent(on_inspection(a), ("image/jpeg", len(data))), idempotency_key="s", path="/"
    )
    a_media = out.items[0].media_asset_id
    assert put(out.items[0], data) == [200]
    body = {
        "inspection_id": str(a.domain.load_inspection),
        "files": [{"content_type": "image/jpeg", "byte_size": 10}],
    }
    intents = f"{base(a.org.id)}/media/upload-intents"

    # Not signed in.
    assert media_api.post(intents, json=body, headers={"Idempotency-Key": "x"}).status_code in (
        401,
        403,
    )
    # A viewer may read but not upload.
    viewer = await add_member(app_db, media_settings, a.org, "viewer")
    assert login(media_api, viewer.email).status_code == 200
    r = media_api.post(intents, json=body, headers={"Idempotency-Key": "x"})
    assert problem(r)["code"] == "permission_denied"
    r = media_api.post(f"{base(a.org.id)}/media/{a_media}/complete", json={"sha256": sha(data)})
    assert problem(r)["code"] == "permission_denied"
    assert media_api.get(f"{base(a.org.id)}/media/{a_media}").status_code == 200

    # Organisation B's admin: A's path is forbidden; A's ids under B's path do not exist.
    b_admin = await add_member(app_db, media_settings, b.org, "org_admin")
    assert login(media_api, b_admin.email).status_code == 200
    assert media_api.get(f"{base(a.org.id)}/media/{a_media}").status_code == 404
    b_path = f"{base(b.org.id)}/media"
    assert media_api.get(f"{b_path}/{a_media}").status_code == 404
    r = media_api.post(f"{b_path}/{a_media}/complete", json={"sha256": sha(data)})
    assert r.status_code == 404
    assert media_api.post(f"{b_path}/{a_media}/abort").status_code == 404
    r = media_api.post(f"{b_path}/upload-intents", json=body, headers={"Idempotency-Key": "y"})
    assert r.status_code == 404  # A's inspection is not B's
    assert (await media.get_media(a.ctx, a_media)).status == "pending"

    # Missing Idempotency-Key.
    b_body = {**body, "inspection_id": str(b.domain.load_inspection)}
    assert problem(media_api.post(f"{b_path}/upload-intents", json=b_body))["status"] == 422
    # Clients cannot name a bucket or a key.
    r = media_api.post(
        f"{b_path}/upload-intents",
        json={**b_body, "storage_key": "orgs/x/evil", "bucket": "other"},
        headers={"Idempotency-Key": "z"},
    )
    assert r.status_code == 422

    # An expired session is rejected.
    async with global_session(app_db) as s:
        await s.execute(
            text(
                "UPDATE core.session SET last_seen_at = now() - interval '13 hours' "
                "WHERE user_id = :u"
            ),
            {"u": b_admin.user_id},
        )
    r = media_api.post(f"{b_path}/upload-intents", json=b_body, headers={"Idempotency-Key": "w"})
    assert r.status_code in (401, 403)
    assert media_api.get(f"{b_path}/{a_media}").status_code == 401


# ----------------------------------------------------------------- validation


async def test_intent_validation(media: MediaService, two_orgs: tuple[Tenant, Tenant]) -> None:
    a, b = two_orgs
    ctx, d = a.ctx, a.domain
    cases: list[tuple[UploadIntentCreate, type[Exception]]] = [
        (intent(on_inspection(a), ("application/zip", 10)), ValidationFailed),  # wrong type
        (intent(on_inspection(a), ("image/jpeg", 25 * MIB + 1)), ValidationFailed),  # too big
        (intent(on_inspection(a), ("video/mp4", 500 * MIB + 1)), ValidationFailed),
        (intent({"load_id": d.load}, ("video/mp4", 10)), ValidationFailed),  # only documents
        (
            UploadIntentCreate(
                inspection_id=d.load_inspection,
                files=[UploadFile(content_type="image/jpeg", byte_size=10, kind="video")],
            ),
            ValidationFailed,
        ),
        (intent(on_inspection(a), *[("image/jpeg", 10)] * 21), ValidationFailed),
        (intent({"inspection_id": uuid.uuid7()}, ("image/jpeg", 10)), NotFound),
        (intent({"inspection_id": b.domain.load_inspection}, ("image/jpeg", 10)), NotFound),
        (intent({"load_id": b.domain.load}, ("application/pdf", 10)), NotFound),
    ]
    for i, (body, error) in enumerate(cases):
        with pytest.raises(error):
            await media.create_intents(ctx, body, idempotency_key=f"v{i}", path="/")
    with pytest.raises(ValidationFailed):  # the key is required
        await media.create_intents(
            ctx, intent(on_inspection(a), ("image/jpeg", 10)), idempotency_key=None, path="/"
        )
    with pytest.raises(ValueError, match="exactly one"):
        UploadIntentCreate(files=[UploadFile(content_type="image/jpeg", byte_size=1)])
    # A load document, and a photo of a paper document, are accepted.
    ok = await media.create_intents(
        ctx,
        intent({"load_id": d.load}, ("application/pdf", 10), ("image/jpeg", 10)),
        idempotency_key="docs",
        path="/",
    )
    assert [i.status for i in ok.items] == ["pending", "pending"]

    # Only an open inspection accepts media.
    inspections = InspectionsService(media.db)
    await inspections.change_status(
        ctx, d.survey_inspection, InspectionStatusUpdate(status="completed"), None
    )
    with pytest.raises(Conflict):
        await media.create_intents(
            ctx,
            intent({"inspection_id": d.survey_inspection}, ("image/jpeg", 10)),
            idempotency_key="closed",
            path="/",
        )


# -------------------------------------------------------------- idempotency


async def test_idempotent_intents(
    app_db: Database, media: MediaService, two_orgs: tuple[Tenant, Tenant]
) -> None:
    a, _ = two_orgs
    body = intent(on_inspection(a), ("image/jpeg", 100), ("application/pdf", 50))
    first = await media.create_intents(a.ctx, body, idempotency_key="same", path="/p")
    again = await media.create_intents(a.ctx, body, idempotency_key="same", path="/p")
    ids = [i.media_asset_id for i in first.items]
    assert [i.media_asset_id for i in again.items] == ids
    # Concurrent repeats wait for the first and replay it.
    racing = await asyncio.gather(
        *[media.create_intents(a.ctx, body, idempotency_key="race", path="/p") for _ in range(5)]
    )
    assert len({tuple(i.media_asset_id for i in r.items) for r in racing}) == 1
    async with tenant_session(app_db, a.ctx) as s:
        count = (
            await s.execute(
                text("SELECT count(*) FROM core.job WHERE media_asset_id = ANY(:ids)"),
                {"ids": ids + [i.media_asset_id for i in racing[0].items]},
            )
        ).scalar_one()
    assert count == 4  # one expiry job per asset, never more
    with pytest.raises(Conflict, match="different request"):
        await media.create_intents(
            a.ctx, intent(on_inspection(a), ("image/jpeg", 101)), idempotency_key="same", path="/p"
        )
    # Keys are per user: another member's identical key is a new request.
    other = TenantContext(a.org.id, a.admin.user_id, Role.ORG_ADMIN)
    assert (await media.create_intents(other, body, idempotency_key="same", path="/p")).items


async def test_replay_signs_fresh_urls_for_the_same_asset(
    media: MediaService, two_orgs: tuple[Tenant, Tenant]
) -> None:
    a, _ = two_orgs
    data = jpeg()
    body = intent(on_inspection(a), ("image/jpeg", len(data)))
    media.policy = dataclasses.replace(media.policy, upload_url_ttl_s=1)
    (stale,) = (await media.create_intents(a.ctx, body, idempotency_key="slow", path="/")).items
    await asyncio.sleep(2)
    assert put(stale, data) == [403]  # the signed URL has expired
    media.policy = dataclasses.replace(media.policy, upload_url_ttl_s=900)
    (fresh,) = (await media.create_intents(a.ctx, body, idempotency_key="slow", path="/")).items
    assert fresh.media_asset_id == stale.media_asset_id
    assert fresh.upload_url != stale.upload_url
    assert put(fresh, data) == [200]
    done = await media.complete(a.ctx, fresh.media_asset_id, MediaComplete(sha256=sha(data)))
    assert done.status == "uploaded"
    # A replay after completion gives no URL.
    (after,) = (await media.create_intents(a.ctx, body, idempotency_key="slow", path="/")).items
    assert (after.status, after.method, after.upload_url) == ("uploaded", None, None)


# ----------------------------------------------------------------- multipart


async def test_multipart_upload(
    app_db: Database, media: MediaService, storage: ObjectStorage, two_orgs: tuple[Tenant, Tenant]
) -> None:
    a, _ = two_orgs
    data = mp4(2 * PART_SIZE + 1234)
    body = intent(on_inspection(a), ("video/mp4", len(data)))
    (item,) = (await media.create_intents(a.ctx, body, idempotency_key="mp", path="/")).items
    assert item.method == "multipart"
    assert item.part_size == PART_SIZE
    assert item.parts is not None
    assert [p.byte_size for p in item.parts] == [PART_SIZE, PART_SIZE, 1234]
    # A replay reuses the same multipart upload (no second one is created).
    (replay,) = (await media.create_intents(a.ctx, body, idempotency_key="mp", path="/")).items
    assert replay.parts is not None
    assert (
        replay.parts[0].upload_url.split("uploadId=")[1].split("&")[0]
        == (item.parts[0].upload_url.split("uploadId=")[1].split("&")[0])
    )
    key = f"orgs/{a.org.id}/media/{item.media_asset_id}/original.mp4"
    assert len(await storage.multipart_uploads_for(key)) == 1

    # Only the first part: incomplete, still pending, and the client can carry on.
    first = item.model_copy(update={"parts": item.parts[:1]})
    assert put(first, data) == [200]
    with pytest.raises(UploadIncomplete, match="1 of 3"):
        await media.complete(a.ctx, item.media_asset_id, MediaComplete(sha256=sha(data)))
    assert (await media.get_media(a.ctx, item.media_asset_id)).status == "pending"
    # A part of the wrong size is refused by storage (its length is signed).
    assert httpx2.put(item.parts[1].upload_url, content=b"short").status_code == 403

    assert put(item, data) == [200, 200, 200]
    done = await media.complete(a.ctx, item.media_asset_id, MediaComplete(sha256=sha(data)))
    assert (done.status, done.processing_status, done.byte_size) == (
        "uploaded",
        "queued",
        len(data),
    )
    assert await storage.multipart_uploads_for(key) == []
    assert (await storage.measure(key, len(data))).sha256.hex() == sha(data)
    # Video: queues a video_frames extraction job alongside expiry.
    assert set(await jobs_for(app_db, a, item.media_asset_id)) == {
        ("media_pending_expiry", "queued"),
        ("video_frames", "queued"),
    }


# -------------------------------------------------------------- verification


async def test_storage_enforces_the_signed_request(
    media: MediaService, storage: ObjectStorage, two_orgs: tuple[Tenant, Tenant]
) -> None:
    a, _ = two_orgs
    data = jpeg()
    (item,) = (
        await media.create_intents(
            a.ctx,
            intent(on_inspection(a), ("image/jpeg", len(data))),
            idempotency_key="e",
            path="/",
        )
    ).items
    assert item.upload_url is not None
    # Wrong length, wrong content type, another key: all refused by storage.
    assert httpx2.put(item.upload_url, content=data[:-1], headers=item.headers).status_code == 403
    wrong_type = {**item.headers, "Content-Type": "image/png"}
    assert httpx2.put(item.upload_url, content=data, headers=wrong_type).status_code == 403
    other_key = item.upload_url.replace(str(item.media_asset_id), str(uuid.uuid7()))
    assert httpx2.put(other_key, content=data, headers=item.headers).status_code == 403
    # Nothing stored, so completion reports the file missing; the asset stays pending.
    with pytest.raises(UploadMissingError):
        await media.complete(a.ctx, item.media_asset_id, MediaComplete(sha256=sha(data)))
    assert (await media.get_media(a.ctx, item.media_asset_id)).status == "pending"
    # An expired signature is refused.
    key = f"orgs/{a.org.id}/media/{item.media_asset_id}/original.jpg"
    expired = storage.presign_put(key, "image/jpeg", len(data), 1)
    await asyncio.sleep(2)
    assert httpx2.put(expired, content=data, headers=item.headers).status_code == 403
    # The browser endpoint cannot list the bucket without a signature.
    bucket_url = f"{media.settings.s3_public_endpoint_url}/{storage.bucket}"
    assert httpx2.get(bucket_url).status_code in (401, 403)


@pytest.mark.parametrize(
    ("declared", "upload", "claimed", "code"),
    [
        ("image/jpeg", png(), None, "content_mismatch"),
        ("image/jpeg", jpeg(), "0" * 64, "checksum_mismatch"),
        ("application/pdf", jpeg(), None, "content_mismatch"),
    ],
    ids=["png-as-jpeg", "wrong-sha256", "jpeg-as-pdf"],
)
async def test_mismatched_files_are_rejected(
    media: MediaService,
    two_orgs: tuple[Tenant, Tenant],
    declared: str,
    upload: bytes,
    claimed: str | None,
    code: str,
) -> None:
    a, _ = two_orgs
    (item,) = (
        await media.create_intents(
            a.ctx, intent(on_inspection(a), (declared, len(upload))), idempotency_key="m", path="/"
        )
    ).items
    assert put(item, upload) == [200]
    body = MediaComplete(sha256=claimed or sha(upload))
    with pytest.raises(UploadRejected) as rejected:
        await media.complete(a.ctx, item.media_asset_id, body)
    assert rejected.value.errors == [{"field": "file", "message": code}]
    out = await media.get_media(a.ctx, item.media_asset_id)
    assert (out.status, out.rejection_code, out.sha256) == ("rejected", code, None)
    with pytest.raises(UploadRejected):  # final: completing again changes nothing
        await media.complete(a.ctx, item.media_asset_id, MediaComplete(sha256=sha(upload)))


async def test_completion_is_idempotent_and_write_once(
    app_db: Database, media: MediaService, storage: ObjectStorage, two_orgs: tuple[Tenant, Tenant]
) -> None:
    a, _ = two_orgs
    data = jpeg()
    (item,) = (
        await media.create_intents(
            a.ctx,
            intent(on_inspection(a), ("image/jpeg", len(data))),
            idempotency_key="i",
            path="/",
        )
    ).items
    assert put(item, data) == [200]
    # Concurrent completions: one acceptance, one rendition job, one audit event.
    results = await asyncio.gather(
        *[
            media.complete(a.ctx, item.media_asset_id, MediaComplete(sha256=sha(data)))
            for _ in range(4)
        ]
    )
    assert {r.status for r in results} == {"uploaded"}
    assert await jobs_for(app_db, a, item.media_asset_id) == [
        ("media_pending_expiry", "queued"),
        ("media_rendition", "queued"),
    ]
    assert (await audit_actions(app_db, a, item.media_asset_id)).count(
        "media.upload_completed"
    ) == 1
    again = await media.complete(a.ctx, item.media_asset_id, MediaComplete(sha256=sha(data)))
    assert again.verified_at == results[0].verified_at
    with pytest.raises(ChecksumConflict):
        await media.complete(a.ctx, item.media_asset_id, MediaComplete(sha256="1" * 64))
    # The URL issued earlier is still within its lifetime, but cannot replace the original.
    tampered = data[:-3] + bytes(b ^ 0xFF for b in data[-3:])
    assert put(item, tampered) == [412]
    key = f"orgs/{a.org.id}/media/{item.media_asset_id}/original.jpg"
    assert (await storage.measure(key, len(data))).sha256.hex() == sha(data)


async def test_abort(
    media: MediaService, storage: ObjectStorage, two_orgs: tuple[Tenant, Tenant]
) -> None:
    a, _ = two_orgs
    data = mp4(2 * PART_SIZE + 10)
    body = intent(on_inspection(a), ("video/mp4", len(data)), ("image/jpeg", 10))
    video, photo = (await media.create_intents(a.ctx, body, idempotency_key="ab", path="/")).items
    assert video.parts is not None
    assert put(video.model_copy(update={"parts": video.parts[:1]}), data) == [200]
    key = f"orgs/{a.org.id}/media/{video.media_asset_id}/original.mp4"
    assert len(await storage.multipart_uploads_for(key)) == 1

    cancelled = await media.abort(a.ctx, video.media_asset_id)
    assert cancelled.status == "cancelled"
    assert await storage.multipart_uploads_for(key) == []
    assert (await media.abort(a.ctx, video.media_asset_id)).status == "cancelled"  # idempotent
    with pytest.raises(UploadClosed):
        await media.complete(a.ctx, video.media_asset_id, MediaComplete(sha256=sha(data)))

    data = jpeg()
    (photo,) = (
        await media.create_intents(
            a.ctx,
            intent(on_inspection(a), ("image/jpeg", len(data))),
            idempotency_key="p",
            path="/",
        )
    ).items
    assert put(photo, data) == [200]
    await media.complete(a.ctx, photo.media_asset_id, MediaComplete(sha256=sha(data)))
    with pytest.raises(UploadClosed):
        await media.abort(a.ctx, photo.media_asset_id)


async def test_storage_not_configured(
    app_db: Database, media_settings: Settings, two_orgs: tuple[Tenant, Tenant]
) -> None:
    a, _ = two_orgs
    svc = MediaService(app_db, media_settings, None)
    with pytest.raises(Exception, match="not configured"):
        await svc.create_intents(
            a.ctx, intent(on_inspection(a), ("image/jpeg", 10)), idempotency_key="n", path="/"
        )
    # Reads still work, without URLs.
    assert (await svc.get_media(a.ctx, a.domain.media)).download_url is None
