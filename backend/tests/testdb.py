"""The dedicated test database: configuration, safety guard and lifecycle.

Integration tests never touch the development database. They use three URLs
for one **test** database, one per identity:

* ``CORE_TEST_DATABASE_URL``: ``core_app`` (what every security test runs as)
* ``CORE_TEST_MIGRATION_DATABASE_URL``: ``core_migrator`` (Alembic)
* ``CORE_TEST_ADMIN_DATABASE_URL``: a superuser, used **only** to drop and
  recreate the test database and to run the bootstrap on it

CI sets all three. Locally, when none is set, they are derived from
``infrastructure/.env`` with the database name ``<POSTGRES_DB>_test``.

The guard (``check_test_database``) refuses any configuration whose database
name does not end in ``_test``, equals the development database name, or whose
three URLs disagree. It runs before anything is dropped.

PostgreSQL roles are cluster-wide: the test database uses the same
``core_app``/``core_migrator`` roles as the development database on the same
server. Test setup **never rotates** their passwords: it only sets one for a
role it creates (a fresh server, as in CI). If a URL's password does not match
the existing role, setup fails and says so; changing it is an explicit
``python -m app.admin.bootstrap --rotate-passwords``.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

import asyncpg
from alembic.config import Config
from sqlalchemy.engine import URL, make_url

from app.admin.bootstrap import bootstrap_database
from app.core.config import (
    APP_ROLE,
    ASYNC_DRIVER,
    MIGRATOR_ROLE,
    REPO_ROOT,
    AdminSettings,
    Settings,
)

TEST_SUFFIX = "_test"
ENV_APP = "CORE_TEST_DATABASE_URL"
ENV_MIGRATOR = "CORE_TEST_MIGRATION_DATABASE_URL"
ENV_ADMIN = "CORE_TEST_ADMIN_DATABASE_URL"
_LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}
ALEMBIC_INI = REPO_ROOT / "database" / "alembic.ini"


def alembic_config(url: URL) -> Config:
    """An Alembic config that migrates ``url`` (env.py still checks the role)."""
    cfg = Config(str(ALEMBIC_INI))
    cfg.attributes["database_url"] = url
    cfg.attributes["configure_logging"] = False
    return cfg


class UnsafeTestDatabaseError(RuntimeError):
    """The test database configuration could point at a non-test database."""


class RolePasswordMismatchError(RuntimeError):
    """A test URL's password does not match the existing (shared) role."""

    __test__ = False


class TestDatabaseNotConfiguredError(RuntimeError):
    """No test database is configured."""

    __test__ = False  # not a pytest test class


@dataclass(frozen=True)
class TestDatabase:
    app_url: URL
    migrator_url: URL
    admin_url: URL

    __test__ = False  # not a pytest test class

    @property
    def name(self) -> str:
        assert self.app_url.database is not None
        return self.app_url.database

    def with_database(self, name: str) -> TestDatabase:
        return TestDatabase(
            self.app_url.set(database=name),
            self.migrator_url.set(database=name),
            self.admin_url.set(database=name),
        )


def _host_key(url: URL) -> tuple[str, int]:
    host = (url.host or "localhost").lower()
    return ("localhost" if host in _LOCAL_HOSTS else host, url.port or 5432)


def _development_database_names(dev_settings: Settings) -> set[str]:
    names = {dev_settings.postgres_db}
    for configured in (dev_settings.database, dev_settings.migration_database):
        if configured is not None and configured.database:
            names.add(configured.database)
    return names


def check_test_database(test_db: TestDatabase, dev_settings: Settings) -> None:
    """Raise ``UnsafeTestDatabaseError`` unless ``test_db`` is clearly a test database."""
    urls = {"app": test_db.app_url, "migrator": test_db.migrator_url, "admin": test_db.admin_url}
    for label, url in urls.items():
        if url.drivername != ASYNC_DRIVER:
            raise UnsafeTestDatabaseError(f"{label} test URL must use {ASYNC_DRIVER}")
        if not url.database:
            raise UnsafeTestDatabaseError(f"{label} test URL has no database name")
    names = {url.database for url in urls.values()}
    servers = {_host_key(url) for url in urls.values()}
    if len(names) != 1 or len(servers) != 1:
        raise UnsafeTestDatabaseError("the three test URLs must name the same database and server")
    name = test_db.name
    if not name.endswith(TEST_SUFFIX) or name == TEST_SUFFIX:
        raise UnsafeTestDatabaseError(f"test database name must end in {TEST_SUFFIX!r}")
    if name in _development_database_names(dev_settings):
        raise UnsafeTestDatabaseError("the test database resolves to the development database")
    if test_db.app_url.username != APP_ROLE:
        raise UnsafeTestDatabaseError(f"{ENV_APP} must connect as {APP_ROLE}")
    if test_db.migrator_url.username != MIGRATOR_ROLE:
        raise UnsafeTestDatabaseError(f"{ENV_MIGRATOR} must connect as {MIGRATOR_ROLE}")


def _parse(name: str, value: str) -> URL:
    try:
        return make_url(value)
    except Exception:
        # Never echo the value: it contains a password.
        raise UnsafeTestDatabaseError(f"{name} is not a valid database URL") from None


def resolve_test_database(
    environ: Mapping[str, str], dev: Settings, admin: AdminSettings
) -> TestDatabase:
    """Read the explicit ``CORE_TEST_*`` URLs, or derive them from local settings."""
    explicit = {k: environ.get(k, "") for k in (ENV_APP, ENV_MIGRATOR, ENV_ADMIN)}
    if any(explicit.values()):
        missing = [k for k, v in explicit.items() if not v]
        if missing:
            raise UnsafeTestDatabaseError(f"set all of the CORE_TEST_* URLs (missing {missing})")
        return TestDatabase(
            _parse(ENV_APP, explicit[ENV_APP]),
            _parse(ENV_MIGRATOR, explicit[ENV_MIGRATOR]),
            _parse(ENV_ADMIN, explicit[ENV_ADMIN]),
        )
    if (
        dev.core_app_password is None
        or dev.core_migrator_password is None
        or admin.postgres_password is None
    ):
        raise TestDatabaseNotConfiguredError(
            "set CORE_TEST_* URLs, or POSTGRES_PASSWORD, CORE_APP_PASSWORD and "
            "CORE_MIGRATOR_PASSWORD in infrastructure/.env"
        )
    name = f"{dev.postgres_db}{TEST_SUFFIX}"

    def url(user: str, password: str) -> URL:
        return URL.create(
            ASYNC_DRIVER,
            username=user,
            password=password,
            host=dev.postgres_host,
            port=dev.postgres_port,
            database=name,
        )

    return TestDatabase(
        url(APP_ROLE, dev.core_app_password.get_secret_value()),
        url(MIGRATOR_ROLE, dev.core_migrator_password.get_secret_value()),
        url(admin.postgres_user, admin.postgres_password.get_secret_value()),
    )


async def _connect(url: URL, database: str | None = None) -> asyncpg.Connection:
    return await asyncpg.connect(
        host=url.host,
        port=url.port,
        user=url.username,
        password=url.password,
        database=database or url.database,
        timeout=5,
        server_settings={"application_name": "core-tests-admin"},
    )


def _quote(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


async def recreate_and_bootstrap(test_db: TestDatabase, dev_settings: Settings) -> None:
    """Drop and recreate the **guarded** test database, then bootstrap it.

    Uses the maintenance database ``postgres``; never connects to the dev DB.
    """
    check_test_database(test_db, dev_settings)
    name = test_db.name
    admin = await _connect(test_db.admin_url, "postgres")
    try:
        await admin.execute(f"DROP DATABASE IF EXISTS {_quote(name)} WITH (FORCE)")
        await admin.execute(f"CREATE DATABASE {_quote(name)}")
    finally:
        await admin.close()

    conn = await _connect(test_db.admin_url)
    try:
        await bootstrap_database(
            conn,
            database=name,
            app_password=test_db.app_url.password,
            migrator_password=test_db.migrator_url.password,
            rotate_passwords=False,  # never change the shared roles' credentials
        )
    finally:
        await conn.close()

    for label, url in (("core_app", test_db.app_url), ("core_migrator", test_db.migrator_url)):
        try:
            login = await _connect(url)
        except asyncpg.InvalidPasswordError:
            raise RolePasswordMismatchError(
                f"the test password for {label} does not match the existing role. Roles are "
                "shared by every database on this server and tests never change them: fix "
                "the password in infrastructure/.env or CORE_TEST_*, or rotate deliberately "
                "with `uv run python -m app.admin.bootstrap --rotate-passwords`"
            ) from None
        await login.close()


async def drop(test_db: TestDatabase, dev_settings: Settings) -> None:
    check_test_database(test_db, dev_settings)
    admin = await _connect(test_db.admin_url, "postgres")
    try:
        await admin.execute(f"DROP DATABASE IF EXISTS {_quote(test_db.name)} WITH (FORCE)")
    finally:
        await admin.close()
