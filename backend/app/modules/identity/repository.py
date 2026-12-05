"""SQL for the identity module. Every function takes an open session.

Tenant tables are only touched inside ``tenant_session`` (or after
``set_tenant_context``), so RLS applies in addition to the explicit
``organization_id`` filters here. Global tables (user, session, auth_event,
auth_throttle) have no RLS and are reached only from this module.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from typing import Any

from sqlalchemy import Row, text
from sqlalchemy.ext.asyncio import AsyncSession


def _rowcount(result: Any) -> int:
    return int(result.rowcount)


# ------------------------------------------------------------------ users


async def find_user_by_email(s: AsyncSession, email: str) -> Row[Any] | None:
    result = await s.execute(
        text(
            'SELECT id, email, display_name, password_hash, disabled_at FROM core."user" '
            "WHERE email = :email"
        ),
        {"email": email},
    )
    return result.one_or_none()


async def get_user(s: AsyncSession, user_id: uuid.UUID) -> Row[Any] | None:
    result = await s.execute(
        text('SELECT id, email, display_name, disabled_at FROM core."user" WHERE id = :id'),
        {"id": user_id},
    )
    return result.one_or_none()


async def get_user_for_update(s: AsyncSession, user_id: uuid.UUID) -> Row[Any] | None:
    result = await s.execute(
        text(
            'SELECT id, email, display_name, password_hash, disabled_at FROM core."user" '
            "WHERE id = :id FOR UPDATE"
        ),
        {"id": user_id},
    )
    return result.one_or_none()


async def insert_user(s: AsyncSession, email: str, display_name: str) -> uuid.UUID:
    """A user without a password: they set one when accepting an invitation."""
    user_id = uuid.uuid7()
    await s.execute(
        text('INSERT INTO core."user" (id, email, display_name) VALUES (:id, :email, :name)'),
        {"id": user_id, "email": email, "name": display_name},
    )
    return user_id


async def insert_registered_user(
    s: AsyncSession, *, email: str, display_name: str, password_hash: str
) -> uuid.UUID:
    """Insert a newly self-registered user with their Argon2id password hash."""
    user_id = uuid.uuid7()
    await s.execute(
        text(
            'INSERT INTO core."user" (id, email, display_name, password_hash) '
            "VALUES (:id, :email, :name, :hash)"
        ),
        {"id": user_id, "email": email, "name": display_name, "hash": password_hash},
    )
    return user_id


async def set_initial_password(
    s: AsyncSession, user_id: uuid.UUID, password_hash: str, display_name: str | None
) -> bool:
    """Set a password only if the user has none. Returns False if one exists."""
    result = await s.execute(
        text(
            'UPDATE core."user" SET password_hash = :hash, '
            "display_name = coalesce(:name, display_name), updated_at = now() "
            "WHERE id = :id AND password_hash IS NULL"
        ),
        {"id": user_id, "hash": password_hash, "name": display_name},
    )
    return _rowcount(result) == 1


async def replace_password_hash(s: AsyncSession, user_id: uuid.UUID, password_hash: str) -> None:
    await s.execute(
        text('UPDATE core."user" SET password_hash = :hash, updated_at = now() WHERE id = :id'),
        {"id": user_id, "hash": password_hash},
    )


async def record_login(s: AsyncSession, user_id: uuid.UUID) -> None:
    await s.execute(
        text('UPDATE core."user" SET last_login_at = now() WHERE id = :id'), {"id": user_id}
    )


# --------------------------------------------------------------- sessions


async def insert_session(
    s: AsyncSession,
    *,
    user_id: uuid.UUID,
    token_hash: bytes,
    absolute_timeout_s: int,
    ip: str | None,
    user_agent: str | None,
) -> uuid.UUID:
    session_id = uuid.uuid7()
    await s.execute(
        text(
            "INSERT INTO core.session (id, user_id, token_hash, expires_at, ip, user_agent) "
            "VALUES (:id, :user_id, :hash, now() + make_interval(secs => :ttl), "
            "CAST(:ip AS inet), :ua)"
        ),
        {
            "id": session_id,
            "user_id": user_id,
            "hash": token_hash,
            "ttl": absolute_timeout_s,
            "ip": ip,
            "ua": user_agent,
        },
    )
    return session_id


async def find_session(s: AsyncSession, token_hash: bytes, idle_timeout_s: int) -> Row[Any] | None:
    """The session with this token hash, its user, and whether it is still valid."""
    result = await s.execute(
        text(
            "SELECT s.id AS session_id, s.user_id, u.email, u.display_name, "
            "       (s.expires_at > now() "
            "        AND s.last_seen_at > now() - make_interval(secs => :idle) "
            "        AND u.disabled_at IS NULL) AS valid, "
            "       s.last_seen_at < now() - interval '60 seconds' AS stale_touch "
            'FROM core.session s JOIN core."user" u ON u.id = s.user_id '
            "WHERE s.token_hash = :hash"
        ),
        {"hash": token_hash, "idle": idle_timeout_s},
    )
    return result.one_or_none()


async def touch_session(s: AsyncSession, session_id: uuid.UUID) -> None:
    await s.execute(
        text("UPDATE core.session SET last_seen_at = now() WHERE id = :id"), {"id": session_id}
    )


async def delete_session_by_hash(s: AsyncSession, token_hash: bytes) -> uuid.UUID | None:
    result = await s.execute(
        text("DELETE FROM core.session WHERE token_hash = :hash RETURNING user_id"),
        {"hash": token_hash},
    )
    row = result.one_or_none()
    return None if row is None else row.user_id


# ------------------------------------------------------------ auth events


async def insert_auth_event(
    s: AsyncSession,
    *,
    event: str,
    user_id: uuid.UUID | None,
    ip: str | None,
    user_agent: str | None,
    request_id: str | None,
) -> None:
    # INSERT only (no RETURNING): core_app has no SELECT on auth_event.
    await s.execute(
        text(
            "INSERT INTO core.auth_event (event, user_id, ip, user_agent, request_id) "
            "VALUES (:event, :user_id, CAST(:ip AS inet), :ua, :rid)"
        ),
        {"event": event, "user_id": user_id, "ip": ip, "ua": user_agent, "rid": request_id},
    )


# --------------------------------------------------------------- throttle


async def throttle_hit(
    s: AsyncSession, *, key_hash: bytes, scope: str, window_s: int
) -> tuple[int, float]:
    """Count one attempt atomically; return (attempts in window, seconds left in window)."""
    result = await s.execute(
        text(
            """
            INSERT INTO core.auth_throttle AS t (key_hash, scope, window_started_at, attempts)
            VALUES (:key, :scope, now(), 1)
            ON CONFLICT (key_hash) DO UPDATE SET
              attempts = CASE
                WHEN t.window_started_at <= now() - make_interval(secs => :window) THEN 1
                ELSE t.attempts + 1 END,
              window_started_at = CASE
                WHEN t.window_started_at <= now() - make_interval(secs => :window) THEN now()
                ELSE t.window_started_at END
            RETURNING attempts,
              extract(epoch FROM (window_started_at + make_interval(secs => :window) - now()))
                AS remaining
            """
        ),
        {"key": key_hash, "scope": scope, "window": window_s},
    )
    row = result.one()
    return int(row.attempts), max(0.0, float(row.remaining))


async def throttle_reset(s: AsyncSession, key_hash: bytes) -> None:
    await s.execute(text("DELETE FROM core.auth_throttle WHERE key_hash = :key"), {"key": key_hash})


async def throttle_cleanup(s: AsyncSession, window_s: int, limit: int = 200) -> None:
    """Delete a bounded batch of expired counters (called opportunistically)."""
    await s.execute(
        text(
            "DELETE FROM core.auth_throttle WHERE key_hash IN ("
            "  SELECT key_hash FROM core.auth_throttle "
            "  WHERE window_started_at < now() - make_interval(secs => :window) "
            "  LIMIT :limit)"
        ),
        {"window": window_s, "limit": limit},
    )


# ----------------------------------------------------------- memberships


async def active_membership_role(
    s: AsyncSession, org_id: uuid.UUID, user_id: uuid.UUID
) -> str | None:
    result = await s.execute(
        text(
            "SELECT role FROM core.membership "
            "WHERE organization_id = :org AND user_id = :user AND status = 'active'"
        ),
        {"org": org_id, "user": user_id},
    )
    return result.scalar_one_or_none()


async def my_active_memberships(s: AsyncSession, user_id: uuid.UUID) -> Sequence[Row[Any]]:
    result = await s.execute(
        text(
            "SELECT m.id AS membership_id, m.organization_id, m.role, o.name, o.slug "
            "FROM core.membership m JOIN core.organization o ON o.id = m.organization_id "
            "WHERE m.user_id = :user AND m.status = 'active' AND o.archived_at IS NULL "
            "ORDER BY o.name, o.id"
        ),
        {"user": user_id},
    )
    return result.all()


async def get_organization(s: AsyncSession, org_id: uuid.UUID) -> Row[Any] | None:
    result = await s.execute(
        text("SELECT id, name, slug, kind, created_at FROM core.organization WHERE id = :org"),
        {"org": org_id},
    )
    return result.one_or_none()


async def insert_organization(
    s: AsyncSession, *, org_id: uuid.UUID, name: str, slug: str, kind: str
) -> None:
    await s.execute(
        text(
            "INSERT INTO core.organization (id, name, slug, kind) VALUES (:id, :name, :slug, :kind)"
        ),
        {"id": org_id, "name": name, "slug": slug, "kind": kind},
    )


async def list_members(s: AsyncSession, org_id: uuid.UUID) -> Sequence[Row[Any]]:
    result = await s.execute(
        text(
            "SELECT m.id, m.user_id, m.role, m.status, m.created_at, u.email, u.display_name "
            'FROM core.membership m JOIN core."user" u ON u.id = m.user_id '
            "WHERE m.organization_id = :org ORDER BY m.created_at, m.id"
        ),
        {"org": org_id},
    )
    return result.all()


async def get_membership_for_update(
    s: AsyncSession, org_id: uuid.UUID, membership_id: uuid.UUID
) -> Row[Any] | None:
    result = await s.execute(
        text(
            "SELECT id, user_id, role, status FROM core.membership "
            "WHERE organization_id = :org AND id = :id FOR UPDATE"
        ),
        {"org": org_id, "id": membership_id},
    )
    return result.one_or_none()


async def get_membership_by_user_for_update(
    s: AsyncSession, org_id: uuid.UUID, user_id: uuid.UUID
) -> Row[Any] | None:
    result = await s.execute(
        text(
            "SELECT id, user_id, role, status FROM core.membership "
            "WHERE organization_id = :org AND user_id = :user FOR UPDATE"
        ),
        {"org": org_id, "user": user_id},
    )
    return result.one_or_none()


async def lock_active_admins(s: AsyncSession, org_id: uuid.UUID) -> list[uuid.UUID]:
    """Lock every active org_admin row, so concurrent demotions serialise."""
    result = await s.execute(
        text(
            "SELECT id FROM core.membership WHERE organization_id = :org "
            "AND role = 'org_admin' AND status = 'active' ORDER BY id FOR UPDATE"
        ),
        {"org": org_id},
    )
    return list(result.scalars())


async def insert_membership(
    s: AsyncSession,
    *,
    org_id: uuid.UUID,
    user_id: uuid.UUID,
    role: str,
    status: str,
    invited_by: uuid.UUID | None,
) -> uuid.UUID:
    membership_id = uuid.uuid7()
    await s.execute(
        text(
            "INSERT INTO core.membership (id, organization_id, user_id, role, status, invited_by) "
            "VALUES (:id, :org, :user, :role, :status, :by)"
        ),
        {
            "id": membership_id,
            "org": org_id,
            "user": user_id,
            "role": role,
            "status": status,
            "by": invited_by,
        },
    )
    return membership_id


async def update_membership(
    s: AsyncSession,
    org_id: uuid.UUID,
    membership_id: uuid.UUID,
    *,
    role: str | None = None,
    status: str | None = None,
    invited_by: uuid.UUID | None = None,
) -> None:
    await s.execute(
        text(
            "UPDATE core.membership SET role = coalesce(:role, role), "
            "status = coalesce(:status, status), invited_by = coalesce(:by, invited_by), "
            "updated_at = now() WHERE organization_id = :org AND id = :id"
        ),
        {"org": org_id, "id": membership_id, "role": role, "status": status, "by": invited_by},
    )


# ------------------------------------------------------------ invitations


async def insert_invitation(
    s: AsyncSession,
    *,
    org_id: uuid.UUID,
    membership_id: uuid.UUID,
    email: str,
    token_hash: bytes,
    invited_by: uuid.UUID,
    ttl_s: int,
) -> Row[Any]:
    result = await s.execute(
        text(
            "INSERT INTO core.invitation (id, organization_id, membership_id, email, token_hash, "
            "invited_by, expires_at) VALUES (:id, :org, :m, :email, :hash, :by, "
            "now() + make_interval(secs => :ttl)) RETURNING id, created_at, expires_at"
        ),
        {
            "id": uuid.uuid7(),
            "org": org_id,
            "m": membership_id,
            "email": email,
            "hash": token_hash,
            "by": invited_by,
            "ttl": ttl_s,
        },
    )
    return result.one()


async def revoke_open_invitations(
    s: AsyncSession, org_id: uuid.UUID, membership_id: uuid.UUID
) -> list[uuid.UUID]:
    result = await s.execute(
        text(
            "UPDATE core.invitation SET revoked_at = now() "
            "WHERE organization_id = :org AND membership_id = :m "
            "AND accepted_at IS NULL AND revoked_at IS NULL RETURNING id"
        ),
        {"org": org_id, "m": membership_id},
    )
    return list(result.scalars())


async def list_invitations(s: AsyncSession, org_id: uuid.UUID) -> Sequence[Row[Any]]:
    result = await s.execute(
        text(
            "SELECT i.id, i.membership_id, i.email, m.role, i.created_at, i.expires_at, "
            "i.accepted_at, i.revoked_at FROM core.invitation i "
            "JOIN core.membership m ON m.organization_id = i.organization_id "
            "AND m.id = i.membership_id WHERE i.organization_id = :org "
            "ORDER BY i.created_at DESC, i.id"
        ),
        {"org": org_id},
    )
    return result.all()


async def find_invitation_by_token(s: AsyncSession, token_hash: bytes) -> Row[Any] | None:
    """Only works inside ``invitation_token_session``: RLS shows that one row."""
    result = await s.execute(
        text("SELECT id, organization_id FROM core.invitation WHERE token_hash = :hash"),
        {"hash": token_hash},
    )
    return result.one_or_none()


async def get_invitation_for_update(
    s: AsyncSession, org_id: uuid.UUID, invitation_id: uuid.UUID
) -> Row[Any] | None:
    result = await s.execute(
        text(
            "SELECT id, membership_id, email, token_hash, expires_at > now() AS unexpired, "
            "accepted_at, revoked_at FROM core.invitation "
            "WHERE organization_id = :org AND id = :id FOR UPDATE"
        ),
        {"org": org_id, "id": invitation_id},
    )
    return result.one_or_none()


async def mark_invitation(
    s: AsyncSession, org_id: uuid.UUID, invitation_id: uuid.UUID, *, accepted: bool
) -> None:
    column = "accepted_at" if accepted else "revoked_at"
    await s.execute(
        text(
            f"UPDATE core.invitation SET {column} = now() "  # noqa: S608 - fixed column name
            "WHERE organization_id = :org AND id = :id"
        ),
        {"org": org_id, "id": invitation_id},
    )


# ------------------------------------------------------------------ audit


async def insert_audit_event(
    s: AsyncSession,
    *,
    org_id: uuid.UUID,
    actor_user_id: uuid.UUID | None,
    action: str,
    entity_type: str,
    entity_id: uuid.UUID | None,
    changes: str,
    request_id: str | None,
) -> None:
    await s.execute(
        text(
            "INSERT INTO core.audit_event (organization_id, actor_user_id, action, entity_type, "
            "entity_id, changes, request_id) VALUES (:org, :actor, :action, :etype, :eid, "
            "CAST(:changes AS jsonb), :rid)"
        ),
        {
            "org": org_id,
            "actor": actor_user_id,
            "action": action,
            "etype": entity_type,
            "eid": entity_id,
            "changes": changes,
            "rid": request_id,
        },
    )
