"""How a handler says a job failed.

Only ``code`` and ``detail`` are stored and logged, so neither may contain
secrets, personal data or raw provider messages. Any other exception counts as
retryable ``unexpected_error`` and only its class name is kept.
"""

from __future__ import annotations

from app.modules.jobs.kinds import ERROR_CODE, ERROR_DETAIL_MAX


class JobError(Exception):
    retryable: bool = True

    def __init__(self, code: str, detail: str | None = None) -> None:
        super().__init__(code)
        self.code = code if ERROR_CODE.fullmatch(code) else "invalid_error_code"
        self.detail = detail[:ERROR_DETAIL_MAX] if detail else None


class RetryableJobError(JobError):
    """Try again later (with backoff) while attempts remain."""


class PermanentJobError(JobError):
    """Never try again: the job fails now."""

    retryable = False
