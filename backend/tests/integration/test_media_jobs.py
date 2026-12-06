"""The media job handlers through the real worker, as ``core_app`` (Task 07).

Expiry: abandoned uploads are expired and their objects removed; completed
uploads are never touched; completion and expiry race safely in either order.
Renditions: upright sRGB JPEGs without metadata, under the execution's own
prefix, made authoritative only by the current execution.
"""

from __future__ import annotations

import asyncio
import hashlib
import io
import shutil
import subprocess
import tempfile
import uuid
from pathlib import Path
from typing import Any

import httpx2
import pytest
from PIL import Image
from sqlalchemy import text

from app.core.config import Settings
from app.core.db import Database
from app.core.storage import ObjectMissing, ObjectStorage, StorageError
from app.core.tenancy import TenantContext, tenant_session
from app.modules.jobs import service as jobs
from app.modules.jobs.kinds import JobKind
from app.modules.jobs.service import Outcome
from app.modules.media.handlers import PendingExpiryHandler, RenditionHandler
from app.modules.media.schemas import MediaComplete, UploadFile, UploadIntentCreate
from app.modules.media.service import MediaService, UploadClosed
from app.worker.handlers import JobHandler, build_handlers
from app.worker.loop import Worker, WorkerConfig
from tests.integration.jobkit import LEASE_S, drain, expire_lease, job_row, make_due
from tests.integration.mediakit import PART_SIZE, Tenant, heic, jpeg, mp4, pdf, png, put, sha

pytestmark = pytest.mark.integration


def worker(
    db: Database, handlers: dict[JobKind, JobHandler], worker_id: str = "test-worker"
) -> Worker:
    config = WorkerConfig(
        worker_id=worker_id,
        poll_interval_s=0.05,
        shutdown_grace_s=0.1,
        lease_s=LEASE_S,
        heartbeat_interval_s=1,
        backoff_base_s=60,
        backoff_max_s=600,
    )
    return Worker(db, config, handlers)


@pytest.fixture
async def run(app_db: Database, media_settings: Settings, storage: ObjectStorage) -> Any:
    """Run the real worker once (both media kinds), after draining earlier tests' jobs."""
    await drain(app_db)

    async def once(store: ObjectStorage | None = None) -> Outcome | None:
        handlers = build_handlers(app_db, media_settings, store or storage)
        return await worker(app_db, handlers).run_once()

    return once


async def upload(
    media: MediaService,
    t: Tenant,
    data: bytes,
    content_type: str = "image/jpeg",
    *,
    complete: bool = True,
    owner: dict[str, Any] | None = None,
) -> uuid.UUID:
    body = UploadIntentCreate(
        **(owner or {"inspection_id": t.domain.load_inspection}),
        files=[UploadFile(content_type=content_type, byte_size=len(data))],
    )
    (item,) = (
        await media.create_intents(t.ctx, body, idempotency_key=str(uuid.uuid4()), path="/")
    ).items
    assert put(item, data) == [200] * (len(item.parts) if item.parts else 1)
    if complete:
        await media.complete(t.ctx, item.media_asset_id, MediaComplete(sha256=sha(data)))
    return item.media_asset_id


async def job_of(db: Database, t: Tenant, media_id: uuid.UUID, kind: str) -> uuid.UUID:
    async with tenant_session(db, t.ctx) as s:
        value: uuid.UUID = (
            await s.execute(
                text("SELECT id FROM core.job WHERE media_asset_id = :m AND kind = :k"),
                {"m": media_id, "k": kind},
            )
        ).scalar_one()
    return value


async def asset(db: Database, t: Tenant, media_id: uuid.UUID) -> Any:
    async with tenant_session(db, t.ctx) as s:
        return (
            await s.execute(text("SELECT * FROM core.media_asset WHERE id = :m"), {"m": media_id})
        ).one()


async def due_expiry(db: Database, t: Tenant, media_id: uuid.UUID) -> uuid.UUID:
    job = await job_of(db, t, media_id, "media_pending_expiry")
    await make_due(db, t.org.id, job)
    return job


async def exists(storage: ObjectStorage, key: str) -> bool:
    try:
        await storage.measure(key, 10**9)
    except ObjectMissing:
        return False
    return True


class FlakyStorage(ObjectStorage):
    """Fails the first ``failures`` deletes and puts, then behaves."""

    def __init__(self, settings: Settings, failures: int = 1) -> None:
        super().__init__(settings)
        self.failures = failures

    def _maybe_fail(self) -> None:
        if self.failures > 0:
            self.failures -= 1
            raise StorageError("SlowDown")

    async def delete(self, key: str) -> None:
        self._maybe_fail()
        await super().delete(key)

    async def put_bytes(self, key: str, data: bytes, content_type: str) -> None:
        self._maybe_fail()
        await super().put_bytes(key, data, content_type)


# --------------------------------------------------------------------- expiry


async def test_expiry_removes_abandoned_uploads(
    app_db: Database,
    media: MediaService,
    storage: ObjectStorage,
    run: Any,
    two_orgs: tuple[Tenant, Tenant],
) -> None:
    a, _ = two_orgs
    single = await upload(media, a, jpeg(), complete=False)
    video = mp4(2 * PART_SIZE + 5)
    body = UploadIntentCreate(
        inspection_id=a.domain.load_inspection,
        files=[UploadFile(content_type="video/mp4", byte_size=len(video))],
    )
    (parts,) = (await media.create_intents(a.ctx, body, idempotency_key="v", path="/")).items
    assert parts.parts is not None
    put(parts.model_copy(update={"parts": parts.parts[:1]}), video)  # an unfinished upload

    for media_id in (single, parts.media_asset_id):
        job = await due_expiry(app_db, a, media_id)
        assert await run() is Outcome.SUCCEEDED
        row = await asset(app_db, a, media_id)
        assert row.status == "expired"
        assert row.objects_removed_at is not None
        assert not await exists(storage, row.storage_key)
        assert await storage.multipart_uploads_for(row.storage_key) == []
        assert (await job_row(app_db, a.org.id, job)).status == "succeeded"
    # Completion after expiry is refused for good.
    with pytest.raises(UploadClosed):
        await media.complete(a.ctx, single, MediaComplete(sha256=sha(jpeg())))


async def test_expiry_never_touches_a_completed_upload(
    app_db: Database,
    media: MediaService,
    storage: ObjectStorage,
    run: Any,
    two_orgs: tuple[Tenant, Tenant],
) -> None:
    a, _ = two_orgs
    data = pdf()
    media_id = await upload(media, a, data, "application/pdf", owner={"load_id": a.domain.load})
    job = await due_expiry(app_db, a, media_id)
    assert await run() is Outcome.SUCCEEDED
    row = await asset(app_db, a, media_id)
    assert (row.status, row.objects_removed_at) == ("uploaded", None)
    assert (await storage.measure(row.storage_key, len(data))).sha256.hex() == sha(data)
    assert (await job_row(app_db, a.org.id, job)).status == "succeeded"


async def test_expiry_then_completion(
    app_db: Database, media: MediaService, run: Any, two_orgs: tuple[Tenant, Tenant]
) -> None:
    a, _ = two_orgs
    data = jpeg()
    media_id = await upload(media, a, data, complete=False)
    await due_expiry(app_db, a, media_id)
    assert await run() is Outcome.SUCCEEDED
    with pytest.raises(UploadClosed):
        await media.complete(a.ctx, media_id, MediaComplete(sha256=sha(data)))
    assert (await asset(app_db, a, media_id)).status == "expired"


async def test_expiry_wins_while_completion_is_verifying(
    app_db: Database,
    media: MediaService,
    storage: ObjectStorage,
    run: Any,
    two_orgs: tuple[Tenant, Tenant],
) -> None:
    """Completion has verified the object; before it takes the row lock, expiry
    commits ``expired`` and deletes the object. Completion must refuse."""
    a, _ = two_orgs
    data = jpeg()
    media_id = await upload(media, a, data, complete=False)
    await due_expiry(app_db, a, media_id)
    verified, resume = asyncio.Event(), asyncio.Event()

    async def pause() -> None:
        verified.set()
        await resume.wait()

    media.after_verify = pause
    completing = asyncio.create_task(
        media.complete(a.ctx, media_id, MediaComplete(sha256=sha(data)))
    )
    await asyncio.wait_for(verified.wait(), 10)
    assert await run() is Outcome.SUCCEEDED  # expiry runs to the end meanwhile
    resume.set()
    with pytest.raises(UploadClosed):
        await completing
    row = await asset(app_db, a, media_id)
    assert (row.status, row.sha256) == ("expired", None)
    assert not await exists(storage, row.storage_key)


async def test_completion_wins_while_expiry_is_waiting(
    app_db: Database,
    media: MediaService,
    storage: ObjectStorage,
    two_orgs: tuple[Tenant, Tenant],
    run: Any,
) -> None:
    """Completion holds the row lock; expiry (claimed, deciding) waits for it,
    then sees ``uploaded`` and leaves everything alone."""
    a, _ = two_orgs
    data = jpeg()
    media_id = await upload(media, a, data, complete=False)
    await due_expiry(app_db, a, media_id)
    locked, release = asyncio.Event(), asyncio.Event()

    async def hold_lock() -> None:
        async with tenant_session(app_db, a.ctx) as s:
            await s.execute(
                text("SELECT 1 FROM core.media_asset WHERE id = :m FOR UPDATE"), {"m": media_id}
            )
            locked.set()
            await release.wait()
            await s.execute(
                text(
                    "UPDATE core.media_asset SET status = 'uploaded', sha256 = :sha, "
                    "verified_at = now(), processing_status = 'queued' WHERE id = :m"
                ),
                {"m": media_id, "sha": hashlib.sha256(data).digest()},
            )

    holder = asyncio.create_task(hold_lock())
    await asyncio.wait_for(locked.wait(), 10)
    expiring = asyncio.create_task(run())
    await asyncio.sleep(0.3)
    assert not expiring.done()  # blocked on the row lock
    release.set()
    await holder
    assert await expiring is Outcome.SUCCEEDED
    row = await asset(app_db, a, media_id)
    assert (row.status, row.objects_removed_at) == ("uploaded", None)
    assert await exists(storage, row.storage_key)


async def test_expiry_retries_storage_failures_and_repeats_harmlessly(
    app_db: Database,
    media: MediaService,
    media_settings: Settings,
    storage: ObjectStorage,
    run: Any,
    two_orgs: tuple[Tenant, Tenant],
) -> None:
    a, _ = two_orgs
    media_id = await upload(media, a, jpeg(), complete=False)
    job = await due_expiry(app_db, a, media_id)
    flaky = FlakyStorage(media_settings, failures=1)
    assert await run(flaky) is Outcome.RESCHEDULED
    row = await asset(app_db, a, media_id)
    assert (row.status, row.objects_removed_at) == ("expired", None)  # decided, not yet removed
    job_state = await job_row(app_db, a.org.id, job)
    assert (job_state.status, job_state.last_error_code) == ("queued", "storage_unavailable")

    # Worker A takes the retry, removes the object, then loses its lease;
    # worker B repeats the whole expiry: harmless, and only B finalises.
    await make_due(app_db, a.org.id, job)
    claim_a = await jobs.claim(app_db, "worker-a", [JobKind.MEDIA_PENDING_EXPIRY], LEASE_S)
    assert claim_a is not None
    apply_a = await PendingExpiryHandler(app_db, storage).run(claim_a)
    assert apply_a is not None
    await expire_lease(app_db, a.org.id, job)
    assert await run() is Outcome.SUCCEEDED
    assert await jobs.finish(app_db, claim_a, apply_a) is Outcome.NOT_CURRENT
    row = await asset(app_db, a, media_id)
    assert row.status == "expired"
    assert row.objects_removed_at is not None
    assert not await exists(storage, row.storage_key)


async def test_expiry_cleans_cancelled_and_rejected_uploads(
    app_db: Database,
    media: MediaService,
    storage: ObjectStorage,
    run: Any,
    two_orgs: tuple[Tenant, Tenant],
) -> None:
    a, _ = two_orgs
    cancelled = await upload(media, a, jpeg(), complete=False)
    await media.abort(a.ctx, cancelled)
    rejected = await upload(media, a, png(), "image/png", complete=False)
    with pytest.raises(Exception, match="did not match"):
        await media.complete(a.ctx, rejected, MediaComplete(sha256="0" * 64))
    rejected_key = (await asset(app_db, a, rejected)).storage_key
    assert await exists(storage, rejected_key)  # kept until the window closes
    for media_id, status in ((cancelled, "cancelled"), (rejected, "rejected")):
        await due_expiry(app_db, a, media_id)
        assert await run() is Outcome.SUCCEEDED
        row = await asset(app_db, a, media_id)
        assert row.status == status
        assert row.objects_removed_at is not None
    assert not await exists(storage, rejected_key)


# ----------------------------------------------------------------- renditions


def decoded(data: bytes) -> Image.Image:
    image = Image.open(io.BytesIO(data))
    image.load()
    return image


async def rendered(
    app_db: Database, storage: ObjectStorage, t: Tenant, media_id: uuid.UUID
) -> tuple[Any, Image.Image, Image.Image, bytes, bytes]:
    row = await asset(app_db, t, media_id)
    assert row.processing_status == "succeeded", row.processing_error_code
    preview = await storage.get_bytes(row.rendition_key, 50 * 1024 * 1024)
    thumb = await storage.get_bytes(row.thumbnail_key, 50 * 1024 * 1024)
    assert hashlib.sha256(preview).digest() == row.rendition_sha256
    assert hashlib.sha256(thumb).digest() == row.thumbnail_sha256
    return row, decoded(preview), decoded(thumb), preview, thumb


async def test_rendition_is_upright_srgb_and_metadata_free(
    app_db: Database,
    media: MediaService,
    storage: ObjectStorage,
    run: Any,
    two_orgs: tuple[Tenant, Tenant],
) -> None:
    a, _ = two_orgs
    data = jpeg(3000, 1000, orientation=6, gps=True)  # rotate 90° clockwise to display
    media_id = await upload(media, a, data)
    job = await job_of(app_db, a, media_id, "media_rendition")
    assert await run() is Outcome.SUCCEEDED
    assert (await job_row(app_db, a.org.id, job)).status == "succeeded"
    row, preview, thumb, preview_bytes, thumb_bytes = await rendered(app_db, storage, a, media_id)

    assert (row.width, row.height) == (1000, 3000)  # upright original
    assert (row.rendition_width, row.rendition_height) == (683, 2048)  # long edge 2048
    assert (row.thumbnail_width, row.thumbnail_height) == (171, 512)
    assert preview.size == (683, 2048)
    assert thumb.size == (171, 512)
    assert preview.format == "JPEG"
    assert preview.mode == "RGB"
    # Upright: the original's left (red) half is now on top.
    top, bottom = preview.getpixel((340, 100)), preview.getpixel((340, 1900))
    assert isinstance(top, tuple)
    assert isinstance(bottom, tuple)
    assert (top[0] > 200, top[2] < 60) == (True, True)
    assert (bottom[2] > 200, bottom[0] < 60) == (True, True)
    # No EXIF (orientation, camera, GPS), ICC or XMP in derived files.
    for image, raw in ((preview, preview_bytes), (thumb, thumb_bytes)):
        assert len(image.getexif()) == 0
        assert not {"exif", "icc_profile", "xmp"} & set(image.info)
        assert b"Exif" not in raw
        assert b"TestCam" not in raw
    # GPS is not stored unless the organisation allows it (default false).
    assert (row.gps_lat, row.gps_lon) == (None, None)
    # Outputs are under this execution's prefix; the original is untouched.
    (execution,) = await executions_of(app_db, a, job)
    prefix = f"orgs/{a.org.id}/media/{media_id}/renditions/{execution}/"
    assert row.rendition_key == prefix + "preview.jpg"
    assert row.thumbnail_key == prefix + "thumbnail.jpg"
    assert (await storage.measure(row.storage_key, len(data))).sha256.hex() == sha(data)
    # The API serves short-lived URLs for both.
    out = await media.get_media(a.ctx, media_id)
    assert out.processing_status == "succeeded"
    assert out.thumbnail_url is not None
    assert httpx2.get(out.thumbnail_url).content == thumb_bytes
    assert out.preview_url is not None
    assert (out.preview_width, out.preview_height) == (683, 2048)


async def executions_of(db: Database, t: Tenant, job: uuid.UUID) -> list[uuid.UUID]:
    async with tenant_session(db, t.ctx) as s:
        rows = await s.execute(
            text("SELECT id FROM core.job_execution WHERE job_id = :j ORDER BY attempt_no"),
            {"j": job},
        )
        return [r.id for r in rows]


async def test_gps_is_stored_only_when_the_organisation_allows_it(
    app_db: Database,
    media: MediaService,
    storage: ObjectStorage,
    run: Any,
    two_orgs: tuple[Tenant, Tenant],
) -> None:
    a, _ = two_orgs
    async with tenant_session(app_db, TenantContext(a.org.id)) as s:
        await s.execute(
            text(
                "UPDATE core.organization SET settings = settings || '{\"store_gps\": true}' "
                "WHERE id = :o"
            ),
            {"o": a.org.id},
        )
    media_id = await upload(media, a, jpeg(gps=True))
    assert await run() is Outcome.SUCCEEDED
    row, preview, *_ = await rendered(app_db, storage, a, media_id)
    assert (float(row.gps_lat), float(row.gps_lon)) == pytest.approx((28.613889, 77.208333))
    assert len(preview.getexif()) == 0  # still stripped from the derived files


async def test_heic_png_and_documents(
    app_db: Database,
    media: MediaService,
    storage: ObjectStorage,
    run: Any,
    two_orgs: tuple[Tenant, Tenant],
) -> None:
    a, _ = two_orgs
    heic_id = await upload(media, a, heic(300, 200), "image/heic")
    assert await run() is Outcome.SUCCEEDED
    row, preview, thumb, *_ = await rendered(app_db, storage, a, heic_id)
    assert (row.width, row.height, preview.size, preview.format) == (300, 200, (300, 200), "JPEG")
    assert thumb.size == (300, 200)  # never enlarged

    png_id = await upload(media, a, png(64, 48, alpha=True), "image/png")
    assert await run() is Outcome.SUCCEEDED
    _, preview, *_ = await rendered(app_db, storage, a, png_id)
    assert preview.mode == "RGB"
    assert preview.getpixel((10, 10)) == pytest.approx((255, 255, 255), abs=3)  # on white

    # A photographed challan (an image document on a load) gets renditions too.
    challan = await upload(media, a, jpeg(), owner={"load_id": a.domain.load})
    assert await run() is Outcome.SUCCEEDED
    assert (await asset(app_db, a, challan)).processing_status == "succeeded"
    # PDFs and videos are kept as they are.
    pdf_id = await upload(media, a, pdf(), "application/pdf", owner={"load_id": a.domain.load})
    out = await media.get_media(a.ctx, pdf_id)
    assert (out.status, out.processing_status, out.thumbnail_url) == (
        "uploaded",
        "not_applicable",
        None,
    )
    assert out.download_url is not None
    assert await run() is None  # nothing queued for it


async def test_unreadable_images_fail_processing_without_retrying(
    app_db: Database, media: MediaService, run: Any, two_orgs: tuple[Tenant, Tenant]
) -> None:
    a, _ = two_orgs
    broken = b"\xff\xd8\xff\xe0" + b"\x00" * 200  # a JPEG header, then nothing usable
    media_id = await upload(media, a, broken)
    job = await job_of(app_db, a, media_id, "media_rendition")
    assert await run() is Outcome.SUCCEEDED  # a handled outcome, not a retry
    out = await media.get_media(a.ctx, media_id)
    assert (out.status, out.processing_status, out.processing_error_code) == (
        "uploaded",
        "failed",
        "image_unreadable",
    )
    assert (await job_row(app_db, a.org.id, job)).attempts == 1


async def test_rendition_retries_storage_failures(
    app_db: Database,
    media: MediaService,
    media_settings: Settings,
    storage: ObjectStorage,
    run: Any,
    two_orgs: tuple[Tenant, Tenant],
) -> None:
    a, _ = two_orgs
    media_id = await upload(media, a, jpeg())
    job = await job_of(app_db, a, media_id, "media_rendition")
    assert await run(FlakyStorage(media_settings, failures=1)) is Outcome.RESCHEDULED
    assert (await asset(app_db, a, media_id)).processing_status == "queued"
    await make_due(app_db, a.org.id, job)
    assert await run() is Outcome.SUCCEEDED
    await rendered(app_db, storage, a, media_id)

    # When every attempt fails, reads report the processing as failed.
    other = await upload(media, a, jpeg())
    other_job = await job_of(app_db, a, other, "media_rendition")
    for _ in range(media_settings.job_max_attempts):
        await make_due(app_db, a.org.id, other_job)
        await run(FlakyStorage(media_settings, failures=5))
    assert (await job_row(app_db, a.org.id, other_job)).status == "failed"
    out = await media.get_media(a.ctx, other)
    assert (out.processing_status, out.processing_error_code) == ("failed", "attempts_exhausted")


class GatedStorage(ObjectStorage):
    """Holds every put until ``release`` is set (to order a stale write last)."""

    def __init__(self, settings: Settings) -> None:
        super().__init__(settings)
        self.reached, self.release = asyncio.Event(), asyncio.Event()

    async def put_bytes(self, key: str, data: bytes, content_type: str) -> None:
        self.reached.set()
        await self.release.wait()
        await super().put_bytes(key, data, content_type)


async def test_a_stale_rendition_worker_never_becomes_authoritative(
    app_db: Database,
    media: MediaService,
    media_settings: Settings,
    storage: ObjectStorage,
    run: Any,
    two_orgs: tuple[Tenant, Tenant],
) -> None:
    """A claims and renders, but its writes are held up past its lease. B
    reclaims and finishes. Then A writes and tries to finish: its objects land
    only under A's own prefix, B's outputs stay authoritative and unchanged."""
    a, _ = two_orgs
    media_id = await upload(media, a, jpeg(1200, 900))
    job = await job_of(app_db, a, media_id, "media_rendition")
    gated = GatedStorage(media_settings)
    claim_a = await jobs.claim(app_db, "worker-a", [JobKind.MEDIA_RENDITION], LEASE_S)
    assert claim_a is not None
    stale = asyncio.create_task(RenditionHandler(app_db, gated, media_settings).run(claim_a))
    await asyncio.wait_for(gated.reached.wait(), 10)
    await expire_lease(app_db, a.org.id, job)

    assert await run() is Outcome.SUCCEEDED  # worker B
    row, *_ = await rendered(app_db, storage, a, media_id)
    a_execution, b_execution = await executions_of(app_db, a, job)
    assert a_execution == claim_a.execution_id
    assert f"/renditions/{b_execution}/" in row.rendition_key
    b_preview = await storage.get_bytes(row.rendition_key, 10**8)

    gated.release.set()  # A's late writes go through now
    apply_a = await stale
    assert apply_a is not None
    a_prefix = f"orgs/{a.org.id}/media/{media_id}/renditions/{a_execution}/"
    assert await exists(storage, a_prefix + "preview.jpg")  # A wrote only under its own prefix
    assert await jobs.finish(app_db, claim_a, apply_a) is Outcome.NOT_CURRENT
    after = await asset(app_db, a, media_id)
    assert (after.rendition_key, after.thumbnail_key) == (row.rendition_key, row.thumbnail_key)
    assert await storage.get_bytes(row.rendition_key, 10**8) == b_preview
    assert after.rendition_sha256 == row.rendition_sha256
    statuses = [e.status for e in await executions_rows(app_db, a, job)]
    assert statuses == ["lost", "succeeded"]


async def executions_rows(db: Database, t: Tenant, job: uuid.UUID) -> list[Any]:
    async with tenant_session(db, t.ctx) as s:
        rows = await s.execute(
            text("SELECT status FROM core.job_execution WHERE job_id = :j ORDER BY attempt_no"),
            {"j": job},
        )
        return list(rows)


def _synth_mp4_bytes(duration_s: float = 4.5) -> bytes:
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg is None:
        pytest.skip("ffmpeg not installed in test environment")
    with tempfile.TemporaryDirectory() as td:
        out = Path(td) / "clip.mp4"
        subprocess.run(  # noqa: S603
            [
                ffmpeg,
                "-nostdin",
                "-hide_banner",
                "-loglevel",
                "error",
                "-f",
                "lavfi",
                "-i",
                f"testsrc=size=320x240:rate=10:duration={duration_s}",
                "-pix_fmt",
                "yuv420p",
                "-c:v",
                "libx264",
                "-y",
                str(out),
            ],
            check=True,
        )
        return out.read_bytes()


async def test_video_frames_extracted_and_eligible_for_inference(
    app_db: Database,
    media: MediaService,
    storage: ObjectStorage,
    run: Any,
    two_orgs: tuple[Tenant, Tenant],
) -> None:
    """Uploading an MP4 enqueues video_frames, extracts EXIF-clean child frames
    readable through Tenant queries, and updates the parent video metadata."""
    a, b = two_orgs
    clip = _synth_mp4_bytes(duration_s=4.5)
    video_id = await upload(media, a, clip, "video/mp4")

    queued = await media.get_media(a.ctx, video_id)
    assert queued.kind == "video"
    assert queued.processing_status == "queued"

    outcome = await run()
    assert outcome is Outcome.SUCCEEDED

    parent = await media.get_media(a.ctx, video_id)
    assert parent.processing_status == "succeeded"
    assert parent.width == 320
    assert parent.height == 240
    assert parent.duration_ms is not None
    assert 4300 <= parent.duration_ms <= 4700
    assert parent.frame_count == 3
    assert parent.thumbnail_url is not None

    listed = (
        await media.list_media(
            a.ctx, inspection_id=a.domain.load_inspection, load_id=None, cursor=None, limit=20
        )
    ).items
    frames = sorted(
        [item for item in listed if item.parent_media_id == video_id],
        key=lambda f: f.frame_index or 0,
    )
    assert len(frames) == 3
    assert [f.frame_index for f in frames] == [0, 1, 2]
    assert [f.frame_timestamp_ms for f in frames] == [0, 2000, 4000]
    assert all(f.kind == "image" for f in frames)
    assert all(f.processing_status == "succeeded" for f in frames)
    assert all(f.preview_url and f.thumbnail_url for f in frames)

    # Tenant isolation: B sees nothing from A's video or extracted frames.
    b_items = (
        await media.list_media(
            b.ctx, inspection_id=b.domain.load_inspection, load_id=None, cursor=None, limit=50
        )
    ).items
    assert not any(item.id == video_id or item.parent_media_id == video_id for item in b_items)

    # Corrupt video fails cleanly via VideoProcessingError (media failed, job done).
    bad_id = await upload(media, a, mp4(2048), "video/mp4")
    assert await run() is Outcome.SUCCEEDED
    bad_out = await media.get_media(a.ctx, bad_id)
    assert bad_out.processing_status == "failed"
    assert bad_out.processing_error_code == "video_unreadable"

    # Extracted child frames are eligible inputs for ModelRun inference.
    async with tenant_session(app_db, a.ctx) as s:
        eligible_count = (
            await s.execute(
                text(
                    "SELECT count(*) FROM core.media_asset "
                    "WHERE organization_id = :org AND inspection_id = :i "
                    "AND status = 'uploaded' AND kind = 'image' "
                    "AND processing_status = 'succeeded' AND parent_media_id = :p"
                ),
                {"org": a.org.id, "i": a.domain.load_inspection, "p": video_id},
            )
        ).scalar_one()
        keys = (
            await s.execute(
                text(
                    "SELECT rendition_key, thumbnail_key FROM core.media_asset "
                    "WHERE parent_media_id = :p"
                ),
                {"p": video_id},
            )
        ).all()
    assert eligible_count == 3
    assert len(keys) == 3
    for r_key, t_key in keys:
        assert await exists(storage, r_key)
        assert await exists(storage, t_key)
