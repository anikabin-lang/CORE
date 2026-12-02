"""Cursor pagination (API_CONTRACTS.md §1): ``?limit=&cursor=`` →
``{"items": [...], "next_cursor": "…" | null}``.

Lists are ordered newest first by ``id`` (UUIDv7, so creation order). The
cursor is the opaque base64url form of the last ``id`` returned; a malformed
cursor is a 422, never a 500.
"""

from __future__ import annotations

import base64
import binascii
import uuid
from collections.abc import Callable, Sequence
from typing import Annotated

from fastapi import Query
from pydantic import BaseModel

from app.core.errors import ValidationFailed

DEFAULT_LIMIT = 50
MAX_LIMIT = 200

Limit = Annotated[int, Query(ge=1, le=MAX_LIMIT, description="Page size")]
Cursor = Annotated[str | None, Query(max_length=64, description="Opaque cursor")]


class Page[T](BaseModel):
    items: list[T]
    next_cursor: str | None


def encode_cursor(last_id: uuid.UUID) -> str:
    return base64.urlsafe_b64encode(last_id.bytes).rstrip(b"=").decode()


def decode_cursor(cursor: str | None) -> uuid.UUID | None:
    if cursor is None:
        return None
    try:
        raw = base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4))
        return uuid.UUID(bytes=raw)
    except binascii.Error, ValueError:
        raise ValidationFailed(
            "The cursor is not valid.", errors=[{"field": "cursor", "message": "invalid cursor"}]
        ) from None


def page[R, T](
    rows: Sequence[R], limit: int, convert: Callable[[R], T], key: Callable[[R], uuid.UUID]
) -> Page[T]:
    """``rows`` were fetched with ``LIMIT limit + 1``."""
    more = len(rows) > limit
    shown = rows[:limit]
    return Page[T](
        items=[convert(r) for r in shown],
        next_cursor=encode_cursor(key(shown[-1])) if more and shown else None,
    )
