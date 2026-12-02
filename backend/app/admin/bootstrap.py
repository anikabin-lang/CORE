"""Database bootstrap: roles, database privileges and the ``core`` schema.

Run once per environment (and again safely at any time) **as the PostgreSQL
superuser**, before ``alembic upgrade head``::

    uv run python -m app.admin.bootstrap

It creates or corrects the three roles from AUTH_AND_ACCESS_CONTROL.md §5.2:

* ``core_migrator``: LOGIN, BYPASSRLS, owns schema ``core``. Alembic only.
* ``core_app``: LOGIN, no BYPASSRLS, owns nothing. API and worker.
* ``core_job_claimer``: NOLOGIN, NOINHERIT. Owner of the job claim function,
  which arrives with the jobs task (Task 06) together with its grants and the
  ``core_migrator`` membership needed to hand the function over.

Role attributes are re-asserted on every run, so a role that drifted (for
example someone granted ``BYPASSRLS`` to ``core_app``) is corrected. Roles are
cluster-wide; the database-level steps apply to the database named by
``POSTGRES_DB`` (or the ``database`` argument).

Passwords never travel or get logged in clear text: the bootstrap sends a
SCRAM-SHA-256 verifier computed locally, which is what PostgreSQL stores anyway.
Nothing here prints a password or a connection URL with a password.

The bootstrap never drops roles, schemas or databases.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import re
import secrets
import sys

import asyncpg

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


async def _ensure_role(conn: asyncpg.Connection, role: str) -> None:
    exists = await conn.fetchval("SELECT 1 FROM pg_catalog.pg_roles WHERE rolname = $1", role)
    if not exists:
        await conn.execute(f"CREATE ROLE {_ident(role)}")
    await conn.execute(f"ALTER ROLE {_ident(role)} WITH {ROLE_ATTRIBUTES[role]}")


_VERIFIER = re.compile(r"^SCRAM-SHA-256\$\d+:[A-Za-z0-9+/=]+\$[A-Za-z0-9+/=]+:[A-Za-z0-9+/=]+$")


async def _set_password(conn: asyncpg.Connection, role: str, password: str) -> None:
    # Only the verifier reaches the server (and any statement log), never the
    # password. Its alphabet is base64 plus "$" and ":", checked before use.
    verifier = scram_sha256_verifier(password)
    if not _VERIFIER.match(verifier):
        raise ValueError("unexpected SCRAM verifier format")
    await conn.execute(f"ALTER ROLE {_ident(role)} WITH PASSWORD '{verifier}'")


async def bootstrap_database(
    conn: asyncpg.Connection,
    *,
    database: str,
    app_password: str,
    migrator_password: str,
) -> None:
    """Create/correct roles, then lock down ``database`` and create schema ``core``.

    ``conn`` must be a superuser connection **to ``database``**.
    """
    is_superuser = await conn.fetchval(
        "SELECT rolsuper FROM pg_catalog.pg_roles WHERE rolname = current_user"
    )
    if not is_superuser:
        raise PermissionError("the bootstrap must run as a PostgreSQL superuser")
    current_db = await conn.fetchval("SELECT current_database()")
    if current_db != database:
        raise ValueError("the bootstrap connection is not to the target database")

    for role in (MIGRATOR_ROLE, APP_ROLE, JOB_CLAIMER_ROLE):
        await _ensure_role(conn, role)
    await _set_password(conn, MIGRATOR_ROLE, migrator_password)
    await _set_password(conn, APP_ROLE, app_password)

    db = _ident(database)
    statements = [
        # Only the two login roles may connect; no temporary tables for anyone.
        f"REVOKE ALL ON DATABASE {db} FROM PUBLIC",
        f"GRANT CONNECT ON DATABASE {db} TO {_ident(MIGRATOR_ROLE)}, {_ident(APP_ROLE)}",
        # Nobody may create objects in public (already the PG15+ default).
        "REVOKE CREATE ON SCHEMA public FROM PUBLIC",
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


async def run(settings: AdminSettings, database: str | None = None) -> str:
    """Bootstrap ``database`` (default ``POSTGRES_DB``). Returns the database name."""
    if settings.core_app_password is None or settings.core_migrator_password is None:
        raise ValueError("CORE_APP_PASSWORD and CORE_MIGRATOR_PASSWORD must both be set")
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
        await bootstrap_database(
            conn,
            database=target,
            app_password=settings.core_app_password.get_secret_value(),
            migrator_password=settings.core_migrator_password.get_secret_value(),
        )
    finally:
        await conn.close()
    return target


def main() -> int:
    settings = load_admin_settings()
    try:
        target = asyncio.run(run(settings))
    except (ValueError, PermissionError) as exc:
        print(f"bootstrap failed: {exc}", file=sys.stderr)
        return 1
    except (OSError, asyncpg.PostgresError) as exc:
        # Class name only: error messages may echo connection details.
        print(f"bootstrap failed: {type(exc).__name__}", file=sys.stderr)
        return 1
    print(
        f"bootstrap ok: roles {MIGRATOR_ROLE}, {APP_ROLE}, {JOB_CLAIMER_ROLE}; "
        f"database {target}; schema {SCHEMA}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
