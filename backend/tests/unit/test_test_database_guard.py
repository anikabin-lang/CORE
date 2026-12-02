"""The guard that keeps integration tests away from the development database."""

from __future__ import annotations

import asyncio

import pytest
from pydantic import SecretStr
from sqlalchemy.engine import make_url

from app.admin.bootstrap import run as run_bootstrap
from app.admin.bootstrap import scram_sha256_verifier
from app.core.config import AdminSettings, Settings
from tests.testdb import (
    ENV_ADMIN,
    ENV_APP,
    ENV_MIGRATOR,
    TestDatabase,
    TestDatabaseNotConfiguredError,
    UnsafeTestDatabaseError,
    check_test_database,
    resolve_test_database,
)


def _test_db(name: str = "core_test", **overrides: str) -> TestDatabase:
    urls = {
        "app": f"postgresql+asyncpg://core_app:a@localhost:5435/{name}",
        "migrator": f"postgresql+asyncpg://core_migrator:m@localhost:5435/{name}",
        "admin": f"postgresql+asyncpg://core:s@localhost:5435/{name}",
    } | overrides
    return TestDatabase(make_url(urls["app"]), make_url(urls["migrator"]), make_url(urls["admin"]))


@pytest.fixture
def dev(clean_env: pytest.MonkeyPatch) -> Settings:
    return Settings(
        _env_file=None,
        postgres_port=5435,
        core_app_password=SecretStr("app-pw"),
        core_migrator_password=SecretStr("mig-pw"),
    )


def test_accepts_a_test_database(dev: Settings) -> None:
    check_test_database(_test_db(), dev)


@pytest.mark.parametrize("name", ["core", "core_dev", "test", "_test", "core_testing"])
def test_rejects_names_without_test_suffix(dev: Settings, name: str) -> None:
    with pytest.raises(UnsafeTestDatabaseError):
        check_test_database(_test_db(name), dev)


def test_rejects_the_development_database_even_with_suffix(clean_env: pytest.MonkeyPatch) -> None:
    dev = Settings(_env_file=None, postgres_db="core_test")
    with pytest.raises(UnsafeTestDatabaseError, match="development database"):
        check_test_database(_test_db("core_test"), dev)


def test_rejects_dev_database_named_by_database_url(clean_env: pytest.MonkeyPatch) -> None:
    dev = Settings(
        _env_file=None,
        database_url=SecretStr("postgresql+asyncpg://core_app:x@localhost/shared_test"),
    )
    with pytest.raises(UnsafeTestDatabaseError, match="development database"):
        check_test_database(_test_db("shared_test"), dev)


def test_rejects_urls_that_disagree(dev: Settings) -> None:
    with pytest.raises(UnsafeTestDatabaseError, match="same database"):
        check_test_database(_test_db(admin="postgresql+asyncpg://core:s@localhost:5435/core"), dev)
    with pytest.raises(UnsafeTestDatabaseError, match="same database"):
        check_test_database(
            _test_db(migrator="postgresql+asyncpg://core_migrator:m@otherhost:5435/core_test"),
            dev,
        )


def test_rejects_wrong_identities(dev: Settings) -> None:
    with pytest.raises(UnsafeTestDatabaseError, match="core_app"):
        check_test_database(
            _test_db(app="postgresql+asyncpg://core:s@localhost:5435/core_test"), dev
        )
    with pytest.raises(UnsafeTestDatabaseError, match="core_migrator"):
        check_test_database(
            _test_db(migrator="postgresql+asyncpg://core_app:a@localhost:5435/core_test"), dev
        )


def test_local_derivation_uses_suffixed_name(dev: Settings, clean_env: pytest.MonkeyPatch) -> None:
    admin = AdminSettings(_env_file=None, postgres_port=5435, postgres_password=SecretStr("s"))
    test_db = resolve_test_database({}, dev, admin)
    assert test_db.name == "core_test"
    assert test_db.app_url.username == "core_app"
    assert test_db.migrator_url.username == "core_migrator"
    assert test_db.admin_url.username == "core"
    check_test_database(test_db, dev)


def test_partial_explicit_configuration_is_refused(dev: Settings) -> None:
    admin = AdminSettings(_env_file=None)
    with pytest.raises(UnsafeTestDatabaseError, match="missing"):
        resolve_test_database({ENV_APP: "postgresql+asyncpg://core_app:a@h/x_test"}, dev, admin)


def test_explicit_configuration(dev: Settings) -> None:
    env = {
        ENV_APP: "postgresql+asyncpg://core_app:a@ci:5432/core_test",
        ENV_MIGRATOR: "postgresql+asyncpg://core_migrator:m@ci:5432/core_test",
        ENV_ADMIN: "postgresql+asyncpg://core:s@ci:5432/core_test",
    }
    test_db = resolve_test_database(env, dev, AdminSettings(_env_file=None))
    assert test_db.app_url.host == "ci"


def test_missing_configuration_is_reported(clean_env: pytest.MonkeyPatch) -> None:
    with pytest.raises(TestDatabaseNotConfiguredError):
        resolve_test_database({}, Settings(_env_file=None), AdminSettings(_env_file=None))


def test_scram_verifier_format() -> None:
    verifier = scram_sha256_verifier("pencil", salt=b"0123456789abcdef")
    assert verifier.startswith("SCRAM-SHA-256$4096:MDEyMzQ1Njc4OWFiY2RlZg==$")
    assert verifier == scram_sha256_verifier("pencil", salt=b"0123456789abcdef")
    assert scram_sha256_verifier("pencil") != scram_sha256_verifier("pencil")  # random salt
    assert "pencil" not in verifier


def test_rotation_requires_both_passwords(clean_env: pytest.MonkeyPatch) -> None:
    # Fails before connecting to anything.
    with pytest.raises(ValueError, match="rotate-passwords"):
        asyncio.run(run_bootstrap(AdminSettings(_env_file=None), rotate_passwords=True))
