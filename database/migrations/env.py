"""Alembic environment for CORE.

* Connects as ``core_migrator`` only. The URL comes from
  ``config.attributes["database_url"]`` (tests) or the backend settings
  (``MIGRATION_DATABASE_URL``, or ``CORE_MIGRATOR_PASSWORD`` + ``POSTGRES_*``).
* Refuses to run as a superuser or as ``core_app``: objects created by a
  superuser would be owned by it, and ``core_app`` must never own anything.
* Migrations are hand-written SQL; there is no autogenerate metadata.
* The version table lives in schema ``core`` (created by the bootstrap).
"""

from __future__ import annotations

import asyncio
from logging.config import fileConfig

from alembic import context
from sqlalchemy import text
from sqlalchemy.engine import URL, Connection
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import MIGRATOR_ROLE, load_settings

SCHEMA = "core"


def _database_url() -> URL:
    url = context.config.attributes.get("database_url")
    if url is None:
        url = load_settings().migration_database
    if url is None:
        raise RuntimeError(
            "No migration database configured: set CORE_MIGRATOR_PASSWORD "
            "(with POSTGRES_HOST/PORT/DB) or MIGRATION_DATABASE_URL"
        )
    if not isinstance(url, URL):
        raise TypeError("config.attributes['database_url'] must be a sqlalchemy URL")
    return url


def _check_identity(connection: Connection) -> None:
    row = connection.execute(
        text(
            "SELECT current_user, r.rolsuper "
            "FROM pg_catalog.pg_roles r WHERE r.rolname = current_user"
        )
    ).one()
    if row.rolsuper:
        raise RuntimeError("Refusing to migrate as a superuser; connect as core_migrator")
    if row.current_user != MIGRATOR_ROLE:
        raise RuntimeError(f"Refusing to migrate as {row.current_user}; connect as core_migrator")
    schema_exists = connection.execute(
        text("SELECT to_regnamespace(:s) IS NOT NULL"), {"s": SCHEMA}
    ).scalar_one()
    if not schema_exists:
        raise RuntimeError(
            "Schema core does not exist: run `uv run python -m app.admin.bootstrap` first"
        )


# core.uuidv7() is what the job-claim functions call. PostgreSQL 18 has uuidv7() built in and
# core.uuidv7() just forwards to it; earlier servers (managed hosts such as Supabase) get this
# equivalent. Column defaults bind to the function when they are created (D-052).
UUIDV7_NATIVE = (
    "CREATE OR REPLACE FUNCTION core.uuidv7() RETURNS uuid "
    "LANGUAGE sql VOLATILE PARALLEL SAFE AS $$ SELECT pg_catalog.uuidv7() $$"
)
UUIDV7_SHIM = """
CREATE OR REPLACE FUNCTION core.uuidv7() RETURNS uuid
LANGUAGE sql VOLATILE PARALLEL SAFE AS $$
  SELECT encode(
    set_bit(set_bit(
      overlay(uuid_send(gen_random_uuid())
              placing substring(
                int8send(floor(extract(epoch FROM clock_timestamp()) * 1000)::bigint)
                FROM 3)
              FROM 1 FOR 6),
      52, 1), 53, 1),
    'hex')::uuid
$$
"""


def _has_native_uuidv7(connection: Connection) -> bool:
    return connection.execute(
        text(
            "SELECT EXISTS (SELECT 1 FROM pg_catalog.pg_proc WHERE proname = 'uuidv7' "
            "AND pronamespace = 'pg_catalog'::regnamespace)"
        )
    ).scalar_one()


def _run_migrations(connection: Connection) -> None:
    _check_identity(connection)
    # Unqualified names must never resolve to another schema's objects. The one exception is
    # schema core on servers older than PostgreSQL 18, for core.uuidv7() (D-052).
    connection.execute(text("SET search_path = pg_catalog, pg_temp"))
    native = _has_native_uuidv7(connection)
    connection.execute(text(UUIDV7_NATIVE if native else UUIDV7_SHIM))
    connection.execute(
        text("GRANT EXECUTE ON FUNCTION core.uuidv7() TO core_app, core_job_claimer")
    )
    if not native:
        connection.execute(text("SET search_path = pg_catalog, core, pg_temp"))
    context.configure(
        connection=connection,
        version_table_schema=SCHEMA,
        transaction_per_migration=True,
    )
    with context.begin_transaction():
        context.run_migrations()


async def _run_online() -> None:
    engine = create_async_engine(
        _database_url(),
        poolclass=NullPool,
        connect_args={"server_settings": {"application_name": "core-migrations"}},
    )
    try:
        async with engine.connect() as connection:
            await connection.run_sync(_run_migrations)
            await connection.commit()
    finally:
        await engine.dispose()


if context.config.config_file_name is not None and context.config.attributes.get(
    "configure_logging", True
):
    fileConfig(context.config.config_file_name, disable_existing_loggers=False)

if context.is_offline_mode():
    raise RuntimeError("Offline (--sql) mode is not supported; migrations run online")

asyncio.run(_run_online())
