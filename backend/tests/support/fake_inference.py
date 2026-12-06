"""FakeInferenceClient: a deterministic test double for the inference service.

TEST ONLY. It is not part of the application and is never started by it. It
never analyses an image: for each media item it returns one of the
hand-written results in ``incoming_load_materials.json``, chosen by the media
id, so the same photo always gets the same result, and it filters them by
``options.min_confidence``. The real model runs in ``ml/serving``.

What it does implement is the service behaviour the application
proposes (DATA_FLOW.md §5.3-5.4, pending Anika), so those paths are tested:

* POST with a new ``request_id``: recorded and accepted (``202``; with
  ``async_mode`` off it answers at once with the result, the ``200`` shortcut).
* POST with a known id and the same fingerprint: **no new inference**. Before
  the media are fetched it takes the fresh URLs; afterwards it returns the
  current state or the stored result. Items that failed only because their
  media could not be fetched are fetched again with the new URLs.
* POST with a known id and a different fingerprint: ``409
  request_fingerprint_mismatch``. A fingerprint that does not match the
  request's own content is refused too (``inference_request_rejected``).
* GET by id: the current state, producing the result if it is still pending.
* After ``retention_s``: ``410`` (``inference_result_expired``) for both.
* Every media item is downloaded through its signed URL and its SHA-256
  checked against the request: a mismatch is the per-item, non-retryable
  ``media_integrity_mismatch``, so a refreshed URL can never stand for other
  content.

Its records live in this process only: two worker processes do not share
them, and a restart forgets them. That costs at most a repeated (deterministic,
free) fake inference; predictions are still written once.

Test hooks: ``unavailable`` (fail the next N calls as transient),
``item_errors`` (per-media errors), ``clock`` (expiry), and the counters
``inferences`` (items actually inferred per request), ``posts`` and ``gets``.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import time
import urllib.error
import urllib.request
import uuid
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

import anyio

from app.modules.inference import catalog
from app.modules.inference.client import (
    FingerprintMismatch,
    InferenceNotFound,
    InferenceRejected,
    InferenceResultExpired,
    InferenceUnavailable,
)
from app.modules.inference.contract import (
    CONTRACT_VERSION,
    InferenceRequest,
    InferenceResult,
    ItemError,
    ItemResult,
    MediaRef,
    ModelInfo,
    Submission,
    TaxonomyRef,
    request_fingerprint,
)

MAX_MEDIA_BYTES = 50 * 1024 * 1024
FETCH_TIMEOUT_S = 15
MEDIA_ACCESS_ERRORS = frozenset({"media_fetch_failed", "media_url_expired"})


@dataclass
class _Record:
    request: InferenceRequest
    created_at: float
    status: Literal["accepted", "succeeded", "partially_succeeded", "failed"] = "accepted"
    items: dict[uuid.UUID, ItemResult] = field(default_factory=dict)


_SAMPLES: dict[str, list[dict[str, Any]]] = {}


def _samples(context: str) -> list[dict[str, Any]]:
    if not _SAMPLES:
        path = Path(__file__).with_name("incoming_load_materials.json")
        raw = json.loads(path.read_text("utf-8"))
        _SAMPLES[raw["context"]] = raw["samples"]
    return _SAMPLES[context]


def _fetch(url: str) -> bytes:
    request = urllib.request.Request(url, method="GET")  # noqa: S310 (signed http(s) URL we made)
    with urllib.request.urlopen(request, timeout=FETCH_TIMEOUT_S) as response:  # noqa: S310
        data: bytes = response.read(MAX_MEDIA_BYTES + 1)
    if len(data) > MAX_MEDIA_BYTES:
        raise ValueError("media too large")
    return data


class FakeInferenceClient:
    adapter: Literal["http"] = "http"
    source: Literal["live"] = "live"

    def __init__(
        self,
        *,
        retention_s: int,
        async_mode: bool = True,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.retention_s = retention_s
        self.async_mode = async_mode
        self.clock = clock
        self._records: dict[uuid.UUID, _Record] = {}
        self._lock = asyncio.Lock()
        # Test hooks and counters.
        self.unavailable = 0
        self.item_errors: dict[uuid.UUID, tuple[str, bool]] = {}
        self.inferences: Counter[uuid.UUID] = Counter()
        self.posts = 0
        self.gets = 0

    # --------------------------------------------------------------- service

    async def submit(self, request: InferenceRequest) -> Submission:
        self.posts += 1
        self._maybe_unavailable()
        if request_fingerprint(request) != request.request_fingerprint:
            raise InferenceRejected("the fingerprint does not match the request content")
        async with self._lock:
            record = self._records.get(request.request_id)
            if record is None:
                record = _Record(request=request, created_at=self.clock())
                self._records[request.request_id] = record
            else:
                self._check_alive(record)
                if record.request.request_fingerprint != request.request_fingerprint:
                    raise FingerprintMismatch("request id reused for different content")
                # Same request: never new inference. Take the fresh URLs, which
                # only matter for media not fetched yet (or whose fetch failed).
                record.request = request
                if record.status != "accepted" and self._media_to_retry(record):
                    record.status = "accepted"
            if record.status == "accepted" and not self.async_mode:
                await self._process(record)
            return self._submission(record)

    async def get(self, request_id: uuid.UUID) -> Submission:
        self.gets += 1
        self._maybe_unavailable()
        async with self._lock:
            record = self._records.get(request_id)
            if record is None:
                raise InferenceNotFound("unknown request id")
            self._check_alive(record)
            if record.status == "accepted":
                await self._process(record)
            return self._submission(record)

    # -------------------------------------------------------------- internals

    def _maybe_unavailable(self) -> None:
        if self.unavailable > 0:
            self.unavailable -= 1
            raise InferenceUnavailable("fake: service unavailable")

    def _check_alive(self, record: _Record) -> None:
        if self.clock() - record.created_at > self.retention_s:
            raise InferenceResultExpired("past the retention period")

    @staticmethod
    def _media_to_retry(record: _Record) -> list[uuid.UUID]:
        return [
            media_id
            for media_id, item in record.items.items()
            if item.error is not None and item.error.code in MEDIA_ACCESS_ERRORS
        ]

    async def _process(self, record: _Record) -> None:
        request = record.request
        retry = set(self._media_to_retry(record))
        for media in request.media:
            if media.media_id in record.items and media.media_id not in retry:
                continue
            record.items[media.media_id] = await self._infer(request, media)
        statuses = {item.status for item in record.items.values()}
        record.status = (
            "succeeded"
            if statuses == {"ok"}
            else "failed"
            if "ok" not in statuses
            else "partially_succeeded"
        )

    async def _infer(self, request: InferenceRequest, media: MediaRef) -> ItemResult:
        scripted = self.item_errors.get(media.media_id)
        if scripted is not None:
            return _error(media.media_id, *scripted)
        try:
            data = await anyio.to_thread.run_sync(_fetch, media.url)
        except urllib.error.HTTPError:
            expired = datetime.now(UTC) >= media.url_expires_at
            code = "media_url_expired" if expired else "media_fetch_failed"
            return _error(media.media_id, code, True)
        except urllib.error.URLError, OSError, ValueError:
            return _error(media.media_id, "media_fetch_failed", True)
        if hashlib.sha256(data).hexdigest() != media.sha256:
            return _error(media.media_id, "media_integrity_mismatch", False)
        self.inferences[request.request_id] += 1
        return _fixture_result(request, media.media_id)

    def _submission(self, record: _Record) -> Submission:
        request = record.request
        if record.status == "accepted":
            return Submission(request_id=request.request_id, status="accepted")
        spec = _spec(request.context)
        result = InferenceResult(
            contract_version=CONTRACT_VERSION,
            request_id=request.request_id,
            status=record.status,
            model=ModelInfo(name=spec.model.name, version=spec.model.version),
            taxonomy=TaxonomyRef(id=spec.taxonomy_id, version=spec.taxonomy_version),
            results=[record.items[m.media_id] for m in request.media],
            timing_ms=0,
        )
        return Submission(request_id=request.request_id, status=record.status, result=result)


def _spec(context: str) -> catalog.ContextSpec:
    spec = catalog.for_context(context)
    if spec is None:
        raise InferenceRejected(f"unknown context {context!r}")
    return spec


def _error(media_id: uuid.UUID, code: str, retryable: bool) -> ItemResult:
    return ItemResult(
        media_id=media_id, status="error", error=ItemError(code=code, retryable=retryable)
    )


def _fixture_result(request: InferenceRequest, media_id: uuid.UUID) -> ItemResult:
    """The fixture chosen by the media id, limited to the requested tasks and
    the minimum confidence. Deterministic; never looks at the pixels."""
    spec = _spec(request.context)
    samples = _samples(spec.context)
    index = int.from_bytes(hashlib.sha256(media_id.bytes).digest()[:4]) % len(samples)
    sample: dict[str, Any] = samples[index]
    floor = float(request.options.get("min_confidence", 0))
    tasks = set(request.tasks)
    return ItemResult.model_validate(
        {
            "media_id": media_id,
            "status": "ok",
            "instances": [i for i in sample.get("instances", []) if i["confidence"] >= floor]
            if "instance" in tasks
            else [],
            "regions": [r for r in sample.get("regions", []) if r["confidence"] >= floor]
            if "region" in tasks
            else [],
            "composition": sample.get("composition") if "composition" in tasks else None,
        }
    )
