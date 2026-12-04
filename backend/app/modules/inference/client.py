"""The model-independent inference interface (D-027).

The worker talks to an inference service only through ``InferenceClient``.
Its behaviour is DATA_FLOW.md §5.3-5.4 (pending Anika): the application
chooses the ``request_id`` (the chunk id) and sends a fingerprint; a repeated
request with the same id and fingerprint never starts new work; a different
fingerprint is refused; results can be fetched by id until they expire.

Two implementations: ``MockInferenceClient`` (``mock.py``, the default) and
``HttpInferenceClient`` (``http.py``) for the local inference service (D-046).
"""

from __future__ import annotations

import uuid
from typing import ClassVar, Literal, Protocol

from app.modules.inference.contract import InferenceRequest, Submission


class InferenceError(Exception):
    code: ClassVar[str] = "inference_error"
    retryable: ClassVar[bool] = False


class InferenceUnavailable(InferenceError):
    """Timeout, connection error, 5xx or ``503 busy``: retry the whole request."""

    code = "inference_unavailable"
    retryable = True


class FingerprintMismatch(InferenceError):
    """``409 request_fingerprint_mismatch``: this id was used for other content."""

    code = "request_fingerprint_mismatch"


class InferenceResultExpired(InferenceError):
    """``410 Gone``: past the service's retention. The user retries as a new run."""

    code = "inference_result_expired"


class InferenceNotFound(InferenceError):
    """``404`` on GET: the service never recorded this id (submit it again)."""

    code = "inference_request_unknown"


class InferenceRejected(InferenceError):
    """Any other refusal of the request itself (4xx): not retried."""

    code = "inference_request_rejected"


class InferenceClient(Protocol):
    @property
    def adapter(self) -> Literal["mock", "http"]: ...

    @property
    def source(self) -> Literal["mock", "live"]: ...

    async def submit(self, request: InferenceRequest) -> Submission:
        """POST: accept (or recognise) the request and return its state."""
        ...

    async def get(self, request_id: uuid.UUID) -> Submission:
        """GET by request id: the current state, with the result when final."""
        ...
