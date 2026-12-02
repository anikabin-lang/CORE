"""Writing ``audit_event`` rows inside the caller's tenant transaction.

``changes`` must not contain secrets or tokens. Free-text personal details
(contacts, vehicle registrations) are kept out of audit records; the record
names the entity and the fields that matter for traceability.
"""

from __future__ import annotations

import json
import uuid
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.tenancy import TenantContext


def _json_default(value: Any) -> str:
    return str(value)  # UUID, Decimal, date, datetime


async def record_audit(
    session: AsyncSession,
    ctx: TenantContext,
    *,
    action: str,
    entity_type: str,
    entity_id: uuid.UUID,
    changes: dict[str, Any],
    request_id: str | None,
) -> None:
    await session.execute(
        text(
            "INSERT INTO core.audit_event (organization_id, actor_user_id, action, entity_type, "
            "entity_id, changes, request_id) VALUES (:org, :actor, :action, :etype, :eid, "
            "CAST(:changes AS jsonb), :rid)"
        ),
        {
            "org": ctx.org_id,
            "actor": ctx.user_id,
            "action": action,
            "etype": entity_type,
            "eid": entity_id,
            "changes": json.dumps(changes, default=_json_default, sort_keys=True),
            "rid": request_id,
        },
    )
