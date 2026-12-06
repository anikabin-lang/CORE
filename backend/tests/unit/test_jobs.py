"""Job queue rules that need no database: backoff, error hygiene, settings."""

from __future__ import annotations

from typing import Any

import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.modules.jobs.errors import PermanentJobError, RetryableJobError
from app.modules.jobs.kinds import JobKind
from app.modules.jobs.service import backoff_s
from app.worker.loop import WorkerConfig, default_worker_id


@pytest.mark.parametrize(
    ("attempt", "expected"),
    [(1, 30), (2, 60), (3, 120), (4, 240), (7, 1920), (8, 3600), (20, 3600)],
)
def test_exponential_backoff_is_capped(attempt: int, expected: float) -> None:
    assert backoff_s(attempt, 30, 3600) == expected


def test_error_codes_are_restricted_and_details_truncated() -> None:
    assert RetryableJobError("storage_unavailable").code == "storage_unavailable"
    assert RetryableJobError("Bad Code: password=x").code == "invalid_error_code"
    assert len(PermanentJobError("too_long", "x" * 2000).detail or "") == 500
    assert RetryableJobError("x").retryable
    assert not PermanentJobError("x").retryable


def test_kinds() -> None:
    assert {str(k) for k in JobKind} == {
        "media_pending_expiry",
        "media_rendition",
        "video_frames",
        "inference_chunk",
    }


def settings(**values: Any) -> Settings:
    return Settings.model_validate({"app_env": "test", **values})


def test_worker_defaults() -> None:
    config = WorkerConfig.from_settings(settings())
    assert config.worker_id == default_worker_id()
    assert (config.lease_s, config.heartbeat_interval_s, config.poll_interval_s) == (60, 20.0, 2.0)
    assert (config.backoff_base_s, config.backoff_max_s) == (30.0, 3600.0)
    assert settings().job_max_attempts == 3
    assert settings(worker_id="w-1").worker_id == "w-1"


@pytest.mark.parametrize(
    "values",
    [
        {"job_lease_s": 29},
        {"job_lease_s": 3601},
        {"job_lease_s": 60, "job_heartbeat_interval_s": 30},  # not below half the lease
        {"job_max_attempts": 0},
        {"job_max_attempts": 21},
        {"job_backoff_base_s": 60, "job_backoff_max_s": 30},
        {"worker_id": ""},
        {"worker_id": "x" * 201},
        {"worker_poll_interval_s": 0},
    ],
)
def test_invalid_worker_settings(values: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        settings(**values)
