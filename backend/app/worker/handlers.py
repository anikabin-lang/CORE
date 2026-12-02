"""Job handlers, by kind.

A handler does its work (object storage, rendering, inference calls) with **no
database transaction open**, then returns an optional ``Apply`` callback with
its domain writes. The worker runs that callback inside the fenced finishing
transaction, so a worker that lost its lease never writes results.

A handler signals failure with ``RetryableJobError`` or ``PermanentJobError``
(app.modules.jobs.errors); anything else is retried as ``unexpected_error``.

No kind has a handler yet: media pending-expiry and renditions arrive with the
upload flow (Task 07). The worker claims only kinds registered here.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Protocol

from app.modules.jobs.kinds import JobKind
from app.modules.jobs.service import Apply, Claim


class JobHandler(Protocol):
    async def run(self, claim: Claim) -> Apply | None: ...


HANDLERS: Mapping[JobKind, JobHandler] = {}
