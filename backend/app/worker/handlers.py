"""Job handlers, by kind.

A handler does its work (object storage, rendering, inference calls) with **no
database transaction open**, then returns an optional ``Apply`` callback with
its domain writes. The worker runs that callback inside the fenced finishing
transaction, so a worker that lost its lease never writes results.

A handler signals failure with ``RetryableJobError`` or ``PermanentJobError``
(app.modules.jobs.errors); anything else is retried as ``unexpected_error``.

Task 07 registers the media kinds (app.modules.media.handlers), Task 08 the
inference chunk (app.modules.inference.handler). The
worker claims only kinds registered here.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.db import Database
from app.core.storage import ObjectStorage
from app.modules.jobs.kinds import JobKind
from app.modules.jobs.service import Apply, Claim


class JobHandler(Protocol):
    async def run(self, claim: Claim) -> Apply | None: ...


@runtime_checkable
class FailureAware(Protocol):
    """A handler whose domain records must follow the job when it fails for
    good (attempts exhausted or a permanent error). Called inside the fenced
    failing transaction; must be idempotent."""

    async def on_failed(self, claim: Claim, s: AsyncSession, error_code: str) -> None: ...


def build_handlers(
    db: Database, settings: Settings, storage: ObjectStorage | None
) -> dict[JobKind, JobHandler]:
    """Every kind with a handler. Media kinds need object storage; without it
    the worker claims none of them (and says so at start-up)."""
    from app.modules.inference.client import InferenceClient
    from app.modules.inference.handler import InferenceChunkHandler
    from app.modules.inference.http import HttpInferenceClient
    from app.modules.media.handlers import (
        PendingExpiryHandler,
        RenditionHandler,
        VideoFramesHandler,
    )

    if storage is None:
        return {}
    token = settings.inference_api_token
    client: InferenceClient = HttpInferenceClient(
        settings.inference_url,
        timeout_s=settings.inference_timeout_s,
        token=token.get_secret_value() if token else None,
    )
    return {
        JobKind.MEDIA_PENDING_EXPIRY: PendingExpiryHandler(db, storage),
        JobKind.MEDIA_RENDITION: RenditionHandler(db, storage, settings),
        JobKind.VIDEO_FRAMES: VideoFramesHandler(db, storage, settings),
        JobKind.INFERENCE_CHUNK: InferenceChunkHandler(db, storage, settings, client),
    }
