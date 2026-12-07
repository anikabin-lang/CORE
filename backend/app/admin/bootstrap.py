"""Database bootstrap: roles, database privileges and the ``core`` schema.

Run once per environment (and again safely at any time) **as the PostgreSQL
superuser**
(on managed PostgreSQL: a role with CREATEROLE and BYPASSRLS), before ``alembic upgrade head``::

    uv run python -m app.admin.bootstrap

It creates or corrects the three roles from AUTH_AND_ACCESS_CONTROL.md §5.2:

* ``core_migrator``: LOGIN, BYPASSRLS, owns schema ``core``. Alembic only.
* ``core_app``: LOGIN, no BYPASSRLS, owns nothing. API and worker.
* ``core_job_claimer``: NOLOGIN, NOINHERIT. Owner of the job claim function
  (migration ``0004``). ``core_migrator`` is its only member, ``WITH INHERIT
  FALSE, SET TRUE, ADMIN FALSE``: enough to hand the function over (and drop
  it in a later migration) without ever holding the claimer's privileges.

Role attributes are re-asserted on every run, so a role that drifted (for
example someone granted ``BYPASSRLS`` to ``core_app``) is corrected. Roles are
cluster-wide; the database-level steps apply to the database named by
``POSTGRES_DB`` (or the ``database`` argument).

**Passwords are not rotated by default.** Roles are shared by every database
on the server (development, test), so a plain run only sets a password for a
role it creates or one that has none. Changing an existing password is an
explicit administrative action::

    uv run python -m app.admin.bootstrap --rotate-passwords

Passwords never travel or get logged in clear text: the bootstrap sends a
SCRAM-SHA-256 verifier computed locally, which is what PostgreSQL stores anyway.
Nothing here prints a password or a connection URL with a password.

The bootstrap never drops roles, schemas or databases.
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import hashlib
import hmac
import re
import secrets
import sys
from enum import StrEnum

import asyncpg
from pydantic import SecretStr

from app.core.config import (
    APP_ROLE,
    JOB_CLAIMER_ROLE,
    MIGRATOR_ROLE,
    AdminSettings,
    load_admin_settings,
)

SCHEMA = "core"
_SCRAM_ITERATIONS = 4096  # PostgreSQL's default scram_iterations
_IDENTIFIER = re.compile(r"^[a-z_][a-z0-9_]{0,62}$")

# Attributes asserted on every run. All three are NOSUPERUSER NOCREATEDB
# NOCREATEROLE NOREPLICATION; only core_migrator may bypass RLS.
ROLE_ATTRIBUTES: dict[str, str] = {
    MIGRATOR_ROLE: "LOGIN INHERIT BYPASSRLS NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION",
    APP_ROLE: "LOGIN INHERIT NOBYPASSRLS NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION",
    JOB_CLAIMER_ROLE: (
        "NOLOGIN NOINHERIT NOBYPASSRLS NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION"
    ),
}


def scram_sha256_verifier(password: str, *, salt: bytes | None = None) -> str:
    """Return the SCRAM-SHA-256 verifier PostgreSQL stores for ``password``.

    Format (RFC 5803 / PostgreSQL ``pg_authid.rolpassword``)::

        SCRAM-SHA-256$<iterations>:<salt>$<StoredKey>:<ServerKey>
    """
    salt = salt if salt is not None else secrets.token_bytes(16)
    salted = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, _SCRAM_ITERATIONS)
    client_key = hmac.digest(salted, b"Client Key", "sha256")
    stored_key = hashlib.sha256(client_key).digest()
    server_key = hmac.digest(salted, b"Server Key", "sha256")

    def b64(raw: bytes) -> str:
        return base64.b64encode(raw).decode("ascii")

    return f"SCRAM-SHA-256${_SCRAM_ITERATIONS}:{b64(salt)}${b64(stored_key)}:{b64(server_key)}"


def _ident(name: str) -> str:
    """Quote a trusted identifier. Rejects anything that is not a plain name."""
    if not _IDENTIFIER.match(name):
        raise ValueError(f"unsupported identifier: {name!r}")
    return f'"{name}"'


_VERIFIER = re.compile(r"^SCRAM-SHA-256\$\d+:[A-Za-z0-9+/=]+\$[A-Za-z0-9+/=]+:[A-Za-z0-9+/=]+$")


async def _set_password(conn: asyncpg.Connection, role: str, password: str) -> None:
    # Only the verifier reaches the server (and any statement log), never the
    # password. Its alphabet is base64 plus "$" and ":", checked before use.
    verifier = scram_sha256_verifier(password)
    if not _VERIFIER.match(verifier):
        raise ValueError("unexpected SCRAM verifier format")
    await conn.execute(f"ALTER ROLE {_ident(role)} WITH PASSWORD '{verifier}'")


class RoleAction(StrEnum):
    """What ``ensure_role`` did. Never includes a secret."""

    CREATED = "created"  # new role, password set if it can log in
    PASSWORD_SET = "password_set"  # noqa: S105 - an action label, not a password
    PASSWORD_ROTATED = "password_rotated"  # noqa: S105 - explicit rotation only
    UNCHANGED = "unchanged"  # attributes re-asserted, password untouched


async def _attributes_this_admin_may_set(
    conn: asyncpg.Connection, role: str, attributes: str
) -> str:
    me = await conn.fetchrow(
        "SELECT rolsuper, rolcreatedb FROM pg_catalog.pg_roles WHERE rolname = current_user"
    )
    if not me["rolsuper"]:
        # A non-superuser may not name SUPERUSER or REPLICATION at all, not even to refuse
        # them. Roles it creates never have them; a pre-existing role that does is refused.
        bad = await conn.fetchval(
            "SELECT bool_or(rolsuper OR rolreplication) "
            "FROM pg_catalog.pg_roles WHERE rolname = $1",
            role,
        )
        if bad:
            raise PermissionError(f"role {role} is a superuser or replication role")
        # Likewise NOCREATEDB, unless the administrator itself holds CREATEDB.
        skip = {"NOSUPERUSER", "NOREPLICATION"} | (set() if me["rolcreatedb"] else {"NOCREATEDB"})
        attributes = " ".join(a for a in attributes.split() if a not in skip)
    return attributes


async def _existing_role(conn: asyncpg.Connection, role: str) -> asyncpg.Record | None:
    # Only a superuser can read pg_authid. Otherwise an existing role is assumed to have the
    # password it was created with (this module always sets one), and is left alone.
    if await conn.fetchval("SELECT has_table_privilege('pg_catalog.pg_authid', 'SELECT')"):
        row = await conn.fetchrow(
            "SELECT rolpassword IS NOT NULL AS has_password "
            "FROM pg_catalog.pg_authid WHERE rolname = $1",
            role,
        )
    else:
        row = await conn.fetchrow(
            "SELECT true AS has_password FROM pg_catalog.pg_roles WHERE rolname = $1", role
        )
    return row


async def ensure_role(
    conn: asyncpg.Connection,
    role: str,
    attributes: str,
    *,
    password: str | None,
    rotate_password: bool = False,
) -> RoleAction:
    """Create ``role`` if missing and re-assert ``attributes``.

    Password handling is deliberately conservative, because roles are
    cluster-wide and shared by every database on the server:

    * a new login role gets ``password``;
    * an existing login role without any password gets ``password``;
    * an existing login role **keeps its password** unless ``rotate_password``.
    """
    can_login = " LOGIN " in f" {attributes} "
    attributes = await _attributes_this_admin_may_set(conn, role, attributes)
    row = await _existing_role(conn, role)
    if row is None:
        if can_login and password is None:
            raise ValueError(f"a password is required to create login role {role}")
        await conn.execute(f"CREATE ROLE {_ident(role)} WITH {attributes}")
        if can_login:
            assert password is not None
            await _set_password(conn, role, password)
        return RoleAction.CREATED

    await conn.execute(f"ALTER ROLE {_ident(role)} WITH {attributes}")
    if not can_login:
        return RoleAction.UNCHANGED
    if rotate_password:
        if password is None:
            raise ValueError(f"a password is required to rotate {role}")
        await _set_password(conn, role, password)
        return RoleAction.PASSWORD_ROTATED
    if not row["has_password"]:
        if password is None:
            raise ValueError(f"login role {role} has no password; provide one")
        await _set_password(conn, role, password)
        return RoleAction.PASSWORD_SET
    return RoleAction.UNCHANGED


async def bootstrap_database(
    conn: asyncpg.Connection,
    *,
    database: str,
    app_password: str | None = None,
    migrator_password: str | None = None,
    rotate_passwords: bool = False,
) -> dict[str, RoleAction]:
    """Create/correct roles, then lock down ``database`` and create schema ``core``.

    ``conn`` must be a superuser connection **to ``database``**. Passwords are
    only needed for roles that are created, have no password, or are being
    rotated (``rotate_passwords=True``, an explicit administrative action).
    Returns what happened to each role.
    """
    admin = await conn.fetchrow(
        "SELECT rolsuper, rolcreaterole, rolbypassrls, current_user AS name "
        "FROM pg_catalog.pg_roles WHERE rolname = current_user"
    )
    is_superuser = bool(admin["rolsuper"])
    # Managed PostgreSQL (Supabase, RDS, ...) has no superuser; its admin role can create
    # roles and bypass RLS, which is all this needs (D-052).
    if not is_superuser and not (admin["rolcreaterole"] and admin["rolbypassrls"]):
        raise PermissionError(
            "the bootstrap must run as a superuser, or a role with CREATEROLE and BYPASSRLS"
        )
    current_db = await conn.fetchval("SELECT current_database()")
    if current_db != database:
        raise ValueError("the bootstrap connection is not to the target database")

    passwords = {MIGRATOR_ROLE: migrator_password, APP_ROLE: app_password, JOB_CLAIMER_ROLE: None}
    actions: dict[str, RoleAction] = {}
    async with conn.transaction():
        for role in (MIGRATOR_ROLE, APP_ROLE, JOB_CLAIMER_ROLE):
            actions[role] = await ensure_role(
                conn,
                role,
                ROLE_ATTRIBUTES[role],
                password=passwords[role],
                rotate_password=rotate_passwords,
            )

    if not is_superuser:
        # A CREATEROLE role administers what it creates but cannot SET ROLE to it or own
        # objects for it until it is a member; it needs that to hand the schema over.
        async with conn.transaction():
            for role in (MIGRATOR_ROLE, APP_ROLE, JOB_CLAIMER_ROLE):
                await conn.execute(
                    f"GRANT {_ident(role)} TO {_ident(admin['name'])} WITH INHERIT TRUE, SET TRUE"
                )
    async with conn.transaction():
        await ensure_claimer_membership(conn, keep=None if is_superuser else admin["name"])

    db = _ident(database)
    # On a managed host the database also serves the host's own services (Supabase Storage,
    # Auth, ...), which rely on PUBLIC's CONNECT; only a superuser-run bootstrap, on a database
    # CORE owns outright, takes it away (D-052).
    lock_down_public = (
        [
            # Only the two login roles may connect; no temporary tables for anyone.
            f"REVOKE ALL ON DATABASE {db} FROM PUBLIC",
            # Nobody may create objects in public (already the PG15+ default).
            "REVOKE CREATE ON SCHEMA public FROM PUBLIC",
        ]
        if is_superuser
        else []
    )
    statements = [
        *lock_down_public,
        f"GRANT CONNECT ON DATABASE {db} TO {_ident(MIGRATOR_ROLE)}, {_ident(APP_ROLE)}",
        f"CREATE SCHEMA IF NOT EXISTS {_ident(SCHEMA)} AUTHORIZATION {_ident(MIGRATOR_ROLE)}",
        f"ALTER SCHEMA {_ident(SCHEMA)} OWNER TO {_ident(MIGRATOR_ROLE)}",
        f"REVOKE ALL ON SCHEMA {_ident(SCHEMA)} FROM PUBLIC",
        # Functions core_migrator creates are not executable by PUBLIC by default;
        # migrations grant EXECUTE explicitly. (Role-wide: per-schema default
        # privileges can only add grants, not remove PUBLIC's.)
        f"ALTER DEFAULT PRIVILEGES FOR ROLE {_ident(MIGRATOR_ROLE)} "
        "REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC",
    ]
    async with conn.transaction():
        for statement in statements:
            await conn.execute(statement)
    return actions


async def ensure_claimer_membership(conn: asyncpg.Connection, keep: str | None = None) -> None:
    """Exactly one member of ``core_job_claimer``: ``core_migrator``, with
    INHERIT FALSE, SET TRUE, ADMIN FALSE. Any other membership (or the right
    member with other options) is drift and is revoked first."""
    claimer, migrator = _ident(JOB_CLAIMER_ROLE), _ident(MIGRATOR_ROLE)
    rows = await conn.fetch(
        "SELECT pg_catalog.pg_get_userbyid(m.member) AS member, "
        "pg_catalog.pg_get_userbyid(m.grantor) AS grantor, m.admin_option, m.inherit_option, "
        "m.set_option FROM pg_catalog.pg_auth_members m "
        "WHERE m.roleid = (SELECT oid FROM pg_catalog.pg_roles WHERE rolname = $1)",
        JOB_CLAIMER_ROLE,
    )
    # ``keep`` is the non-superuser administrator, whose own membership is how it administers
    # the role; it is not drift.
    rows = [r for r in rows if r["member"] != keep]
    wanted = [r for r in rows if r["member"] == MIGRATOR_ROLE]
    exact = (
        len(rows) == 1
        and len(wanted) == 1
        and (wanted[0]["admin_option"], wanted[0]["inherit_option"], wanted[0]["set_option"])
        == (False, False, True)
    )
    if exact:
        return
    for row in rows:
        await conn.execute(
            f"REVOKE {claimer} FROM {_ident(row['member'])} "
            f"GRANTED BY {_ident(row['grantor'])} CASCADE"
        )
    await conn.execute(f"GRANT {claimer} TO {migrator} WITH INHERIT FALSE, SET TRUE, ADMIN FALSE")


def _secret(value: SecretStr | None) -> str | None:
    return None if value is None else value.get_secret_value()


async def run(
    settings: AdminSettings, database: str | None = None, *, rotate_passwords: bool = False
) -> tuple[str, dict[str, RoleAction]]:
    """Bootstrap ``database`` (default ``POSTGRES_DB``)."""
    if rotate_passwords and (
        settings.core_app_password is None or settings.core_migrator_password is None
    ):
        raise ValueError("--rotate-passwords needs CORE_APP_PASSWORD and CORE_MIGRATOR_PASSWORD")
    target = database or settings.postgres_db
    url = settings.admin_url(target)
    conn = await asyncpg.connect(
        host=url.host,
        port=url.port,
        user=url.username,
        password=url.password,
        database=url.database,
        server_settings={"application_name": "core-bootstrap"},
    )
    try:
        actions = await bootstrap_database(
            conn,
            database=target,
            app_password=_secret(settings.core_app_password),
            migrator_password=_secret(settings.core_migrator_password),
            rotate_passwords=rotate_passwords,
        )
    finally:
        await conn.close()
    return target, actions


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m app.admin.bootstrap",
        description="Create or correct the CORE database roles, privileges and schema.",
    )
    parser.add_argument(
        "--rotate-passwords",
        action="store_true",
        help=(
            "set the core_app and core_migrator passwords from CORE_APP_PASSWORD and "
            "CORE_MIGRATOR_PASSWORD even if they already have one. Roles are cluster-wide: "
            "this changes the credentials of every database on the server."
        ),
    )
    args = parser.parse_args(argv)
    settings = load_admin_settings()
    try:
        target, actions = asyncio.run(run(settings, rotate_passwords=args.rotate_passwords))
    except (ValueError, PermissionError) as exc:
        print(f"bootstrap failed: {exc}", file=sys.stderr)
        return 1
    except (OSError, asyncpg.PostgresError) as exc:
        # Class name only: error messages may echo connection details.
        print(f"bootstrap failed: {type(exc).__name__}", file=sys.stderr)
        return 1
    roles = ", ".join(f"{role} {action}" for role, action in actions.items())
    print(f"bootstrap ok: roles ({roles}); database {target}; schema {SCHEMA}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
