"""Job handlers, by kind.

A handler does its work (object storage, rendering, inference calls) with **no
database transaction open**, then returns an optional ``Apply`` callback with
its domain writes. The worker runs that callback inside the fenced finishing
transaction, so a worker that lost its lease never writes results.

A handler signals failure with ``RetryableJobError`` or ``PermanentJobError``
(app.modules.jobs.errors); anything else is retried as ``unexpected_error``.

Task 07 registers the media kinds (app.modules.media.handlers). The worker
claims only kinds registered here.
"""

from __future__ import annotations

from typing import Protocol

from app.core.config import Settings
from app.core.db import Database
from app.core.storage import ObjectStorage
from app.modules.jobs.kinds import JobKind
from app.modules.jobs.service import Apply, Claim


class JobHandler(Protocol):
    async def run(self, claim: Claim) -> Apply | None: ...


def build_handlers(
    db: Database, settings: Settings, storage: ObjectStorage | None
) -> dict[JobKind, JobHandler]:
    """Every kind with a handler. Media kinds need object storage; without it
    the worker claims none of them (and says so at start-up)."""
    from app.modules.media.handlers import PendingExpiryHandler, RenditionHandler

    if storage is None:
        return {}
    return {
        JobKind.MEDIA_PENDING_EXPIRY: PendingExpiryHandler(db, storage),
        JobKind.MEDIA_RENDITION: RenditionHandler(db, storage, settings),
    }
