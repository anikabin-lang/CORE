"""``InferenceClient`` over HTTP, for the local inference service (D-046).

Standard library only. No proxies and no redirects: the configured address is
the only place a request, with its signed media URLs, can go. Neither URLs nor
response bodies are logged.
"""

from __future__ import annotations

import asyncio
import urllib.error
import urllib.request
import uuid
from typing import Any, Literal

from pydantic import ValidationError

from app.modules.inference.client import (
    FingerprintMismatch,
    InferenceNotFound,
    InferenceRejected,
    InferenceResultExpired,
    InferenceUnavailable,
)
from app.modules.inference.contract import InferenceRequest, Submission

MAX_RESPONSE_BYTES = 64 * 1024 * 1024


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args: Any, **kwargs: Any) -> None:
        return None


class HttpInferenceClient:
    adapter: Literal["http"] = "http"
    source: Literal["live"] = "live"

    def __init__(self, base_url: str, timeout_s: float = 30.0, token: str | None = None) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout_s = timeout_s
        self._auth = {"Authorization": f"Bearer {token}"} if token else {}
        self._opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect)

    async def submit(self, request: InferenceRequest) -> Submission:
        body = request.model_dump_json().encode()
        return await asyncio.to_thread(self._call, "/v1/inferences", request.request_id, body)

    async def get(self, request_id: uuid.UUID) -> Submission:
        path = f"/v1/inferences/{request_id}"
        return await asyncio.to_thread(self._call, path, request_id, None)

    def _call(self, path: str, request_id: uuid.UUID, body: bytes | None) -> Submission:
        call = urllib.request.Request(  # noqa: S310 - the scheme is validated in Settings
            self.base_url + path,
            data=body,
            headers={
                "Content-Type": "application/json",
                "X-Request-ID": str(request_id),
                **self._auth,
            },
            method="GET" if body is None else "POST",
        )
        try:
            with self._opener.open(call, timeout=self.timeout_s) as response:
                raw = response.read(MAX_RESPONSE_BYTES + 1)
        except urllib.error.HTTPError as exc:
            exc.close()
            if exc.code >= 500:
                raise InferenceUnavailable from None
            if exc.code == 404 and body is None:
                raise InferenceNotFound from None
            if exc.code == 409:
                raise FingerprintMismatch from None
            if exc.code == 410:
                raise InferenceResultExpired from None
            raise InferenceRejected from None
        except urllib.error.URLError, OSError:  # refused, reset, timed out
            raise InferenceUnavailable from None
        if len(raw) > MAX_RESPONSE_BYTES:
            raise InferenceRejected
        try:
            submission = Submission.model_validate_json(raw)
        except ValidationError:
            raise InferenceRejected from None
        final = submission.status not in ("accepted", "running")
        if submission.request_id != request_id or final != (submission.result is not None):
            raise InferenceRejected
        return submission
