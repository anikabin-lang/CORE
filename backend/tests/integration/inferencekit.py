"""Model-run test kit: ready images, the mock adapter, the chunk handler and a
worker that runs only inference jobs.

Images go through the real Task 07 flow (signed upload, completion, rendition
job), so the mock inference service fetches real renditions from SeaweedFS
through signed URLs and checks their SHA-256. Chunks hold two inputs here so
that runs with a few images have several chunks.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

import pytest
from sqlalchemy import text

from app.core.config import Settings
from app.core.db import Database
from app.core.storage import ObjectStorage
from app.core.tenancy import TenantContext, tenant_session
from app.modules.inference.handler import InferenceChunkHandler
from app.modules.inference.mock import MockInferenceClient
from app.modules.inference.schemas import ModelRunCreate, ModelRunOut
from app.modules.inference.service import ModelRunService
from app.modules.jobs.kinds import JobKind
from app.modules.jobs.service import Outcome
from app.modules.media.handlers import RenditionHandler
from app.modules.media.schemas import MediaComplete, UploadFile, UploadIntentCreate
from app.modules.media.service import MediaService
from app.worker.loop import Worker, WorkerConfig
from tests.integration.jobkit import LEASE_S, drain
from tests.integration.mediakit import Tenant, jpeg, put, sha

CHUNK_SIZE = 2


def worker_config(worker_id: str = "test-worker") -> WorkerConfig:
    return WorkerConfig(
        worker_id=worker_id,
        poll_interval_s=0.05,
        shutdown_grace_s=0.1,
        lease_s=LEASE_S,
        heartbeat_interval_s=1,
        backoff_base_s=60,
        backoff_max_s=600,
    )


@dataclass
class Rig:
    db: Database
    settings: Settings
    storage: ObjectStorage
    media: MediaService
    runs: ModelRunService
    client: MockInferenceClient
    handler: InferenceChunkHandler

    def worker(self, worker_id: str = "test-worker") -> Worker:
        return Worker(self.db, worker_config(worker_id), {JobKind.INFERENCE_CHUNK: self.handler})

    async def run_once(self) -> Outcome | None:
        return await self.worker().run_once()

    async def run_all(self, limit: int = 50) -> list[Outcome]:
        """Process inference jobs until none is due."""
        outcomes: list[Outcome] = []
        for _ in range(limit):
            outcome = await self.run_once()
            if outcome is None:
                return outcomes
            outcomes.append(outcome)
        raise AssertionError("inference jobs kept coming")

    async def images(
        self, t: Tenant, count: int, inspection: uuid.UUID, start: int = 0
    ) -> list[uuid.UUID]:
        """Uploaded images (distinct bytes from ``start``) with ready renditions."""
        ids = []
        for i in range(start, start + count):
            data = jpeg(320 + 16 * i, 240)
            body = UploadIntentCreate(
                inspection_id=inspection,
                files=[UploadFile(content_type="image/jpeg", byte_size=len(data))],
            )
            (item,) = (
                await self.media.create_intents(
                    t.ctx, body, idempotency_key=str(uuid.uuid4()), path="/"
                )
            ).items
            assert put(item, data) == [200]
            await self.media.complete(t.ctx, item.media_asset_id, MediaComplete(sha256=sha(data)))
            ids.append(item.media_asset_id)
        renderer = Worker(
            self.db,
            worker_config("renderer"),
            {JobKind.MEDIA_RENDITION: RenditionHandler(self.db, self.storage, self.settings)},
        )
        while await renderer.run_once() is not None:
            pass
        return ids

    async def start(
        self,
        t: Tenant,
        inspection: uuid.UUID,
        media: Sequence[uuid.UUID] | None = None,
        *,
        key: str | None = None,
        tasks: list[Any] | None = None,
    ) -> ModelRunOut:
        body = ModelRunCreate(
            inspection_id=inspection,
            media_asset_ids=list(media) if media is not None else None,
            tasks=tasks,
        )
        return await self.runs.create(
            t.ctx, body, idempotency_key=key or str(uuid.uuid4()), path="/model-runs"
        )


@pytest.fixture
def inference_settings(media_settings: Settings) -> Settings:
    return media_settings.model_copy(
        update={
            "inference_chunk_size": CHUNK_SIZE,
            "inference_poll_interval_s": 0.01,
            "inference_poll_timeout_s": 5.0,
        }
    )


@pytest.fixture
async def rig(app_db: Database, inference_settings: Settings, storage: ObjectStorage) -> Rig:
    await drain(app_db)  # earlier tests' leftover jobs must not be claimed here
    client = MockInferenceClient(
        retention_s=inference_settings.mock_inference_retention_s, async_mode=True
    )
    return Rig(
        db=app_db,
        settings=inference_settings,
        storage=storage,
        media=MediaService(app_db, inference_settings, storage),
        runs=ModelRunService(app_db, inference_settings, storage),
        client=client,
        handler=InferenceChunkHandler(app_db, storage, inference_settings, client),
    )


async def rows(db: Database, org: uuid.UUID, sql: str, **params: Any) -> list[Any]:
    async with tenant_session(db, TenantContext(org)) as s:
        return list((await s.execute(text(sql), {"org": org, **params})).all())


async def chunks_of(db: Database, org: uuid.UUID, run_id: uuid.UUID) -> list[Any]:
    return await rows(
        db,
        org,
        "SELECT c.*, j.id AS job_id, j.status AS job_status, j.attempts "
        "FROM core.model_run_chunk c JOIN core.job j ON j.model_run_chunk_id = c.id "
        "WHERE c.organization_id = :org AND c.model_run_id = :run ORDER BY c.sequence_no",
        run=run_id,
    )


async def inputs_of(db: Database, org: uuid.UUID, run_id: uuid.UUID) -> list[Any]:
    return await rows(
        db,
        org,
        "SELECT * FROM core.model_run_input WHERE organization_id = :org AND model_run_id = :run "
        "ORDER BY media_asset_id",
        run=run_id,
    )


async def predictions_of(db: Database, org: uuid.UUID, run_id: uuid.UUID) -> list[Any]:
    return await rows(
        db,
        org,
        "SELECT * FROM core.prediction WHERE organization_id = :org AND model_run_id = :run "
        "ORDER BY media_asset_id, result_index",
        run=run_id,
    )


async def run_status(db: Database, org: uuid.UUID, run_id: uuid.UUID) -> str:
    (row,) = await rows(
        db,
        org,
        "SELECT status FROM core.model_run WHERE organization_id = :org AND id = :run",
        run=run_id,
    )
    return str(row.status)
