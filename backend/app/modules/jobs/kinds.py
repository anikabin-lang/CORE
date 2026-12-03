"""The controlled list of job kinds (D-025).

Must equal the ``kind`` CHECK on ``core.job`` and the kinds
``core.claim_next_job`` accepts (tests/integration/test_jobs_db.py checks
both). A new kind is a migration: a typed target column, the CHECKs and a new
claim function.
"""

from __future__ import annotations

import re
from enum import StrEnum


class JobKind(StrEnum):
    # Delete an upload that was never completed, after its intent expires
    # (FILE_STORAGE.md). Target: media_asset. Enqueued by the upload-intent
    # flow (Task 07), scheduled for the intent's expiry time.
    MEDIA_PENDING_EXPIRY = "media_pending_expiry"
    # Make the thumbnail and preview renditions of a stored image. Target:
    # media_asset. Enqueued when an upload completes (Task 07), available at once.
    MEDIA_RENDITION = "media_rendition"
    # Send one model-run chunk to the inference adapter and record its results.
    # Target: model_run_chunk. Enqueued with the model run (Task 08).
    INFERENCE_CHUNK = "inference_chunk"


# Same limits as the database CHECKs.
ERROR_CODE = re.compile(r"^[a-z][a-z0-9_]{0,63}$")
ERROR_DETAIL_MAX = 500
WORKER_ID_MAX = 200
LEASE_MIN_S, LEASE_MAX_S = 30, 3600
MAX_ATTEMPTS_LIMIT = 20
