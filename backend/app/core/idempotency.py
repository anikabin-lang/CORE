"""``Idempotency-Key`` handling on ``core.idempotency_key`` (DATA_FLOW.md §5.1).

``begin`` runs inside the caller's tenant transaction, before the caller's
writes, and ``finish`` stores the response in the same transaction. So the key
and the work commit or roll back together, and a concurrent request with the
same key waits on the unique index, then replays the committed response.

* same key, same request: the stored response is returned (a replay);
* same key, different request: ``409 idempotency_key_reused``;
* an expired key (24 h) is replaced as if it had never been used.

Keys are per (organisation, user).
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import Conflict, ValidationFailed
from app.core.tenancy import TenantContext

KEY_MAX = 255


class IdempotencyKeyReused(Conflict):
    code = "idempotency_key_reused"


def validate_key(key: str | None) -> str:
    if key is None or not 1 <= len(key) <= KEY_MAX or not key.isprintable():
        raise ValidationFailed(
            "An Idempotency-Key header (1-255 printable characters) is required.",
            errors=[{"field": "Idempotency-Key", "message": "required"}],
        )
    return key


def request_hash(method: str, path: str, body: Any) -> bytes:
    canonical = json.dumps(
        {"method": method, "path": path, "body": body}, sort_keys=True, separators=(",", ":")
    )
    return hashlib.sha256(canonical.encode()).digest()


async def begin(
    s: AsyncSession, ctx: TenantContext, key: str, digest: bytes
) -> dict[str, Any] | None:
    """Take ``key`` for this request; return the stored response if this is a replay."""
    assert ctx.user_id is not None, "idempotency keys belong to a user"
    params = {"org": ctx.org_id, "user": ctx.user_id, "key": key, "hash": digest}
    insert = text(
        "INSERT INTO core.idempotency_key (organization_id, user_id, key, request_hash) "
        "VALUES (:org, :user, :key, :hash) "
        "ON CONFLICT (organization_id, user_id, key) DO NOTHING RETURNING id"
    )
    if (await s.execute(insert, params)).first() is not None:
        return None
    row = (
        await s.execute(
            text(
                "SELECT request_hash, response_body, expires_at <= now() AS expired "
                "FROM core.idempotency_key "
                "WHERE organization_id = :org AND user_id = :user AND key = :key FOR UPDATE"
            ),
            params,
        )
    ).one()
    if row.expired:
        await s.execute(
            text(
                "DELETE FROM core.idempotency_key "
                "WHERE organization_id = :org AND user_id = :user AND key = :key"
            ),
            params,
        )
        await s.execute(insert, params)
        return None
    if bytes(row.request_hash) != digest:
        raise IdempotencyKeyReused("This Idempotency-Key was used for a different request.")
    stored: dict[str, Any] = row.response_body
    return stored


async def finish(
    s: AsyncSession, ctx: TenantContext, key: str, status: int, body: dict[str, Any]
) -> None:
    await s.execute(
        text(
            "UPDATE core.idempotency_key SET response_status = :status, "
            "response_body = CAST(:body AS jsonb) "
            "WHERE organization_id = :org AND user_id = :user AND key = :key"
        ),
        {
            "org": ctx.org_id,
            "user": ctx.user_id,
            "key": key,
            "status": status,
            "body": json.dumps(body),
        },
    )
