"""Migration and bootstrap correctness, on a separate scratch test database.

These tests read catalogs and run Alembic as ``core_migrator``. The bootstrap
tests use the superuser test URL because creating roles requires it. Nothing
here is used to argue that ``core_app`` is restricted; that is ``test_rls.py``.
"""

from __future__ import annotations

import asyncio
from typing import Any

import asyncpg
import pytest
from alembic import command

from app.admin.bootstrap import bootstrap_database
from app.core.config import APP_ROLE, JOB_CLAIMER_ROLE, MIGRATOR_ROLE
from tests.testdb import TestDatabase, alembic_config

pytestmark = pytest.mark.integration

IDENTITY_TABLES = {
    "organization",
    "user",
    "session",
    "membership",
    "invitation",
    "audit_event",
    "idempotency_key",
}

_SNAPSHOT_QUERIES = {
    "tables": """
        SELECT relname, relkind::text AS relkind, relrowsecurity, relforcerowsecurity,
               pg_catalog.pg_get_userbyid(relowner) AS owner
        FROM pg_catalog.pg_class
        WHERE relnamespace = 'core'::regnamespace ORDER BY relname""",
    "indexes": """
        SELECT indexname, indexdef FROM pg_catalog.pg_indexes
        WHERE schemaname = 'core' ORDER BY indexname""",
    "constraints": """
        SELECT conrelid::regclass::text AS tbl, conname, pg_catalog.pg_get_constraintdef(oid) AS def
        FROM pg_catalog.pg_constraint
        WHERE connamespace = 'core'::regnamespace ORDER BY 1, 2""",
    "policies": """
        SELECT tablename, policyname, cmd, roles::text[] AS roles, qual, with_check
        FROM pg_catalog.pg_policies WHERE schemaname = 'core' ORDER BY 1, 2""",
    "functions": """
        SELECT p.proname, pg_catalog.pg_get_functiondef(p.oid) AS def,
               coalesce(p.proacl::text[], '{}') AS acl
        FROM pg_catalog.pg_proc p WHERE p.pronamespace = 'core'::regnamespace ORDER BY 1""",
    "triggers": """
        SELECT tgrelid::regclass::text AS tbl, tgname FROM pg_catalog.pg_trigger
        WHERE NOT tgisinternal
          AND tgrelid IN (SELECT oid FROM pg_catalog.pg_class
                          WHERE relnamespace = 'core'::regnamespace)
        ORDER BY 1, 2""",
    "table_grants": """
        SELECT table_name, grantee, privilege_type FROM information_schema.role_table_grants
        WHERE table_schema = 'core' AND grantee <> 'core_migrator' ORDER BY 1, 2, 3""",
    "column_grants": """
        SELECT table_name, column_name, grantee, privilege_type
        FROM information_schema.column_privileges
        WHERE table_schema = 'core' AND grantee IN ('core_app', 'core_job_claimer')
          AND (table_name, grantee, privilege_type) NOT IN (
            SELECT table_name, grantee, privilege_type FROM information_schema.role_table_grants
            WHERE table_schema = 'core')
        ORDER BY 1, 2, 3, 4""",
    "schema_usage": """
        SELECT has_schema_privilege('core_app', 'core', 'USAGE') AS app_usage,
               has_schema_privilege('core_job_claimer', 'core', 'USAGE') AS claimer_usage,
               has_schema_privilege('core_job_claimer', 'core', 'CREATE') AS claimer_create""",
    "function_owners": """
        SELECT p.proname, pg_catalog.pg_get_userbyid(p.proowner), p.prosecdef
        FROM pg_catalog.pg_proc p WHERE p.pronamespace = 'core'::regnamespace ORDER BY 1""",
    "version": """
        SELECT version_num FROM core.alembic_version""",
}


async def _connect(url: Any) -> asyncpg.Connection:
    return await asyncpg.connect(
        host=url.host,
        port=url.port,
        user=url.username,
        password=url.password,
        database=url.database,
        timeout=5,
    )


async def _snapshot(db: TestDatabase) -> dict[str, list[tuple[Any, ...]]]:
    conn = await _connect(db.migrator_url)
    try:
        has_version_table = await conn.fetchval(
            "SELECT to_regclass('core.alembic_version') IS NOT NULL"
        )
        snap: dict[str, list[tuple[Any, ...]]] = {}
        for name, sql in _SNAPSHOT_QUERIES.items():
            if name == "version" and not has_version_table:
                snap[name] = []
                continue
            snap[name] = [tuple(r) for r in await conn.fetch(sql)]
        return snap
    finally:
        await conn.close()


def snapshot(db: TestDatabase) -> dict[str, list[tuple[Any, ...]]]:
    return asyncio.run(_snapshot(db))


async def _roles(db: TestDatabase) -> dict[str, tuple[bool, bool, bool]]:
    conn = await _connect(db.migrator_url)
    try:
        rows = await conn.fetch(
            "SELECT rolname, rolcanlogin, rolinherit, rolbypassrls FROM pg_catalog.pg_roles "
            "WHERE rolname = ANY($1::text[])",
            [APP_ROLE, MIGRATOR_ROLE, JOB_CLAIMER_ROLE],
        )
        return {r["rolname"]: (r["rolcanlogin"], r["rolinherit"], r["rolbypassrls"]) for r in rows}
    finally:
        await conn.close()


EXPECTED_ROLES = {
    MIGRATOR_ROLE: (True, True, True),
    APP_ROLE: (True, True, False),
    JOB_CLAIMER_ROLE: (False, False, False),
}


AUTH_TABLES = {"auth_event", "auth_throttle"}  # revision 0002
DOMAIN_TABLES = {  # revision 0003
    "site",
    "project",
    "building",
    "pre_demolition_survey",
    "incoming_load",
    "weighbridge_record",
    "inspection",
    "media_asset",
}
JOB_TABLES = {"job", "job_execution"}  # revision 0004
INFERENCE_TABLES = {  # revision 0006
    "model_run",
    "model_run_chunk",
    "model_run_input",
    "prediction",
    "human_review",
}
INVENTORY_TABLES = {"component_inventory_item", "component_evidence"}  # revision 0007
HEAD = "0014"


def pg_function_def(snap: dict[str, list[tuple[Any, ...]]], name: str) -> str:
    return next(str(row[1]) for row in snap["functions"] if row[0] == name)


def _tables(snap: dict[str, list[tuple[Any, ...]]]) -> set[str]:
    return {row[0] for row in snap["tables"] if row[1] == "r"}


def test_upgrade_downgrade_upgrade_cycle(migration_test_database: TestDatabase) -> None:
    db = migration_test_database
    cfg = alembic_config(db.migrator_url)

    empty = snapshot(db)
    assert empty["tables"] == []
    assert empty["schema_usage"] == [(False, False, False)]

    # Revision 0001 alone.
    command.upgrade(cfg, "0001")
    at_0001 = snapshot(db)
    assert _tables(at_0001) == IDENTITY_TABLES | {"alembic_version"}
    assert at_0001["version"] == [("0001",)]
    assert at_0001["schema_usage"] == [(True, False, False)]
    assert {row[0] for row in at_0001["policies"]} == IDENTITY_TABLES - {"user", "session"}
    # core.uuidv7 exists only where the server lacks the built-in one (before PostgreSQL 18, D-052).
    assert {row[0] for row in at_0001["functions"]} - {"uuidv7"} == {
        "current_org_id",
        "current_user_id",
        "reject_append_only_change",
    }

    # Revision 0002.
    command.upgrade(cfg, "0002")
    at_0002 = snapshot(db)
    assert _tables(at_0002) == IDENTITY_TABLES | AUTH_TABLES | {"alembic_version"}
    assert ("invitation", "invitation_by_token") in {(r[0], r[1]) for r in at_0002["policies"]}
    assert "current_invitation_token_hash" in {row[0] for row in at_0002["functions"]}

    # Revision 0003.
    command.upgrade(cfg, "0003")
    at_0003 = snapshot(db)
    assert _tables(at_0003) == IDENTITY_TABLES | AUTH_TABLES | DOMAIN_TABLES | {"alembic_version"}
    assert {row[0] for row in at_0003["policies"]} >= DOMAIN_TABLES
    assert "media_asset_requires_open_inspection" in {row[0] for row in at_0003["functions"]}
    assert at_0003["triggers"]
    assert at_0003["indexes"]

    # Revision 0004: the job queue and the claim function.
    command.upgrade(cfg, "0004")
    at_0004 = snapshot(db)
    assert _tables(at_0004) == (
        IDENTITY_TABLES | AUTH_TABLES | DOMAIN_TABLES | JOB_TABLES | {"alembic_version"}
    )

    # Revision 0005: media upload state, status machine and new column grants.
    command.upgrade(cfg, "0005")
    at_0005 = snapshot(db)
    first = at_0005
    assert "media_asset_guard" in {row[0] for row in first["functions"]}
    assert ("core.media_asset", "media_asset_guard") in {(r[0], r[1]) for r in first["triggers"]}
    statuses = {r[1]: r[2] for r in first["constraints"] if r[0] == "core.media_asset"}
    assert "'expired'" in statuses["media_asset_status_check"]
    assert "'cancelled'" in statuses["media_asset_status_check"]
    assert {"media_asset_rendition_key_scoped", "media_asset_thumbnail_key_scoped"} <= set(statuses)
    media_updates = {
        r[1] for r in first["column_grants"] if r[0] == "media_asset" and r[3] == "UPDATE"
    }
    assert {"processing_status", "objects_removed_at", "verified_at"} <= media_updates
    assert "storage_key" not in media_updates  # keys are fixed at creation
    assert _tables(first) == (
        IDENTITY_TABLES | AUTH_TABLES | DOMAIN_TABLES | JOB_TABLES | {"alembic_version"}
    )

    # Revision 0006: model runs, predictions, reviews; inference_chunk jobs.
    command.upgrade(cfg, "0006")
    at_0006 = snapshot(db)

    # Revision 0007: component inventory and evidence.
    command.upgrade(cfg, "0007")
    at_0007 = snapshot(db)

    # Revision 0008: one prediction CHECK relaxed.
    command.upgrade(cfg, "0008")
    at_0008 = snapshot(db)

    # Revision 0009: registration auth_event and auth_throttle CHECKs extended.
    command.upgrade(cfg, "0009")
    at_0009 = snapshot(db)

    # Revision 0011: human_review supports 'uncertain' decision.
    command.upgrade(cfg, "0011")
    at_0011 = snapshot(db)

    # Revision 0012: child video frames and the video_frames job kind.
    command.upgrade(cfg, "0012")
    at_0012 = snapshot(db)

    # Revision 0013: model runs and predictions come only from the model service.
    command.upgrade(cfg, "0013")
    at_0013 = snapshot(db)

    # Head (0014): indexes for the dashboard summary and the status filters (D-053).
    command.upgrade(cfg, "head")
    first = snapshot(db)
    assert _tables(first) == (
        IDENTITY_TABLES
        | AUTH_TABLES
        | DOMAIN_TABLES
        | JOB_TABLES
        | INFERENCE_TABLES
        | INVENTORY_TABLES
        | {"alembic_version"}
    )
    tables = {row[0]: row for row in first["tables"]}
    assert all(tables[t][2] and tables[t][3] for t in INFERENCE_TABLES | INVENTORY_TABLES)
    assert {row[0] for row in first["policies"]} >= INFERENCE_TABLES | INVENTORY_TABLES
    assert {
        p
        for t, g, p in {(r[0], r[1], r[2]) for r in first["table_grants"]}
        if t == "component_evidence" and g == APP_ROLE
    } == {"SELECT", "INSERT"}
    job_checks = {r[1]: r[2] for r in first["constraints"] if r[0] == "core.job"}
    assert "'inference_chunk'" in job_checks["job_kind_check"]
    assert "'video_frames'" in job_checks["job_kind_check"]
    assert "model_run_chunk_id" in job_checks["job_target_matches_kind"]
    media_checks = {r[1]: r[2] for r in first["constraints"] if r[0] == "core.media_asset"}
    assert "media_asset_frame_fields_complete" in media_checks
    assert "media_asset_frame_is_image" in media_checks
    grants = {(r[0], r[1], r[2]) for r in first["table_grants"]}
    for table in ("prediction", "human_review"):  # append-only: no UPDATE or DELETE
        assert {p for t, g, p in grants if t == table and g == APP_ROLE} == {"SELECT", "INSERT"}
    triggers = {(r[0], r[1]) for r in first["triggers"]}
    assert ("core.prediction", "prediction_no_update") in triggers
    assert ("core.human_review", "human_review_no_update") in triggers
    assert ("core.model_run", "model_run_requires_open_inspection") in triggers
    assert ("core.component_inventory_item", "component_inventory_item_guard") in triggers
    assert ("core.component_evidence", "component_evidence_guard") in triggers
    assert ("core.component_evidence", "component_evidence_no_update") in triggers
    assert (
        "core.pre_demolition_survey",
        "pre_demolition_survey_completion_guard",
    ) in triggers
    claimer_columns = {
        r[1] for r in first["column_grants"] if r[0] == "job" and r[2] == JOB_CLAIMER_ROLE
    }
    assert "model_run_chunk_id" in claimer_columns
    assert "model_run_chunk_id" in pg_function_def(first, "claim_next_job")
    auth_event_checks = {r[1]: r[2] for r in first["constraints"] if r[0] == "core.auth_event"}
    assert "'register_succeeded'" in auth_event_checks["auth_event_event_check"]
    assert "'register_failed'" in auth_event_checks["auth_event_event_check"]
    assert "'register_throttled'" in auth_event_checks["auth_event_event_check"]
    auth_throttle_checks = {
        r[1]: r[2] for r in first["constraints"] if r[0] == "core.auth_throttle"
    }
    assert "'register_ip'" in auth_throttle_checks["auth_throttle_scope_check"]
    assert "'register_email'" in auth_throttle_checks["auth_throttle_scope_check"]
    assert first["version"] == [(HEAD,)]
    # The claimer can use the schema but not create in it once the migration is done.
    assert first["schema_usage"] == [(True, True, False)]
    owners = {name: (owner, definer) for name, owner, definer in first["function_owners"]}
    assert owners["claim_next_job"] == (JOB_CLAIMER_ROLE, True)
    assert {n for n, (o, _) in owners.items() if o == JOB_CLAIMER_ROLE} == {"claim_next_job"}
    assert not any(definer for n, (_, definer) in owners.items() if n != "claim_next_job")
    # Nothing in the schema but that function belongs to the claimer.
    assert {row[4] for row in first["tables"]} == {MIGRATOR_ROLE}
    acl = {row[0]: row[2] for row in first["functions"]}
    assert sorted(acl["claim_next_job"]) == sorted(
        [f"{APP_ROLE}=X/{JOB_CLAIMER_ROLE}", f"{JOB_CLAIMER_ROLE}=X/{JOB_CLAIMER_ROLE}"]
    )

    dashboard_indexes = {
        "incoming_load_status_idx",
        "incoming_load_origin_kind_idx",
        "incoming_load_received_idx",
        "inspection_status_idx",
        "project_status_idx",
    }
    assert dashboard_indexes <= {r[0] for r in first["indexes"]}

    # Downgrade one revision at a time: exactly the earlier catalogs again.
    command.downgrade(cfg, "-1")
    assert snapshot(db) == at_0013
    command.downgrade(cfg, "-1")
    assert snapshot(db) == at_0012
    command.downgrade(cfg, "-1")
    assert snapshot(db) == at_0011
    command.downgrade(cfg, "-1")
    assert snapshot(db) == at_0009
    command.downgrade(cfg, "-1")
    assert snapshot(db) == at_0008
    command.downgrade(cfg, "-1")
    assert snapshot(db) == at_0007
    command.downgrade(cfg, "-1")
    assert snapshot(db) == at_0006
    command.downgrade(cfg, "-1")
    assert snapshot(db) == at_0005
    command.downgrade(cfg, "-1")
    assert snapshot(db) == at_0004
    command.downgrade(cfg, "-1")
    assert snapshot(db) == at_0003
    command.downgrade(cfg, "-1")
    assert snapshot(db) == at_0002
    command.downgrade(cfg, "-1")
    assert snapshot(db) == at_0001

    # Downgrade to base: everything the revisions created is gone.
    command.downgrade(cfg, "base")
    down = snapshot(db)
    assert {row[0] for row in down["tables"]} == {"alembic_version", "alembic_version_pkc"}
    # core.uuidv7() is created by the migration runner, not a revision, so it survives (D-052).
    assert [f for f in down["functions"] if f[0] != "uuidv7"] == []
    for key in ("policies", "triggers", "table_grants", "column_grants"):
        assert down[key] == [], key
    assert [i for i in down["indexes"] if i[0] != "alembic_version_pkc"] == []
    assert down["schema_usage"] == [(False, False, False)]
    assert down["version"] == []
    # Roles and the schema belong to the bootstrap and survive a downgrade.
    assert asyncio.run(_roles(db)) == EXPECTED_ROLES

    # Upgrade again: identical catalog.
    command.upgrade(cfg, "head")
    assert snapshot(db) == first

    # Repeated upgrade is a no-op.
    command.upgrade(cfg, "head")
    assert snapshot(db) == first


def test_migrations_refuse_a_superuser(migration_test_database: TestDatabase) -> None:
    db = migration_test_database
    with pytest.raises(RuntimeError, match="superuser"):
        command.upgrade(alembic_config(db.admin_url), "head")
    assert snapshot(db)["tables"] == []


def test_migrations_refuse_core_app(migration_test_database: TestDatabase) -> None:
    db = migration_test_database
    with pytest.raises(RuntimeError, match="core_app"):
        command.upgrade(alembic_config(db.app_url), "head")
    assert snapshot(db)["tables"] == []


async def _bootstrap_again(db: TestDatabase, drift: str | None = None) -> None:
    conn = await _connect(db.admin_url)
    try:
        if drift:
            await conn.execute(drift)
        # Existing roles: a plain bootstrap needs no passwords at all.
        await bootstrap_database(conn, database=db.name)
    finally:
        # Never leave a drifted role behind, even if the bootstrap failed.
        await conn.execute(f'ALTER ROLE "{JOB_CLAIMER_ROLE}" NOLOGIN NOINHERIT')
        await conn.close()


def test_bootstrap_is_idempotent_and_corrects_drift(migration_test_database: TestDatabase) -> None:
    db = migration_test_database
    asyncio.run(_bootstrap_again(db))
    asyncio.run(_bootstrap_again(db, drift=f'ALTER ROLE "{JOB_CLAIMER_ROLE}" LOGIN INHERIT'))
    assert asyncio.run(_roles(db)) == EXPECTED_ROLES
    # The passwords it set (as SCRAM verifiers) work: both login roles can connect.
    for url in (db.app_url, db.migrator_url):
        assert asyncio.run(_current_user(url)) == url.username


async def _claimer_members(db: TestDatabase) -> list[tuple[str, bool, bool, bool]]:
    conn = await _connect(db.migrator_url)
    try:
        rows = await conn.fetch(
            "SELECT pg_catalog.pg_get_userbyid(member) AS member, admin_option, "
            "inherit_option, set_option FROM pg_catalog.pg_auth_members "
            "WHERE roleid = (SELECT oid FROM pg_catalog.pg_roles WHERE rolname = $1) "
            "ORDER BY 1",
            JOB_CLAIMER_ROLE,
        )
        return [tuple(r) for r in rows]
    finally:
        await conn.close()


# core_migrator may SET ROLE core_job_claimer (to hand over and drop the claim
# function) but never inherits its privileges; nobody else is a member.
EXPECTED_CLAIMER_MEMBERS = [(MIGRATOR_ROLE, False, False, True)]


@pytest.mark.parametrize(
    "drift",
    [
        f'GRANT "{JOB_CLAIMER_ROLE}" TO "{APP_ROLE}"',
        f'REVOKE "{JOB_CLAIMER_ROLE}" FROM "{MIGRATOR_ROLE}"',
        f'GRANT "{JOB_CLAIMER_ROLE}" TO "{MIGRATOR_ROLE}" WITH INHERIT TRUE',
        f'GRANT "{JOB_CLAIMER_ROLE}" TO "{MIGRATOR_ROLE}" WITH ADMIN TRUE',
    ],
)
def test_bootstrap_sets_exactly_one_claimer_membership(
    migration_test_database: TestDatabase, drift: str
) -> None:
    db = migration_test_database
    assert asyncio.run(_claimer_members(db)) == EXPECTED_CLAIMER_MEMBERS
    try:
        asyncio.run(_bootstrap_again(db, drift=drift))
        corrected = asyncio.run(_claimer_members(db))
    finally:
        asyncio.run(_bootstrap_again(db))
    assert corrected == EXPECTED_CLAIMER_MEMBERS


async def _current_user(url: Any) -> str:
    conn = await _connect(url)
    try:
        return str(await conn.fetchval("SELECT current_user"))
    finally:
        await conn.close()


async def _bootstrap_as(db: TestDatabase) -> None:
    conn = await _connect(db.migrator_url)
    try:
        await bootstrap_database(
            conn, database=db.name, app_password="x" * 32, migrator_password="y" * 32
        )
    finally:
        await conn.close()


def test_bootstrap_refuses_a_non_superuser(migration_test_database: TestDatabase) -> None:
    with pytest.raises(PermissionError):
        asyncio.run(_bootstrap_as(migration_test_database))


def test_migration_0009_downgrade_fails_safely_with_registration_events(
    migration_test_database: TestDatabase,
) -> None:
    db = migration_test_database
    cfg = alembic_config(db.migrator_url)
    command.upgrade(cfg, "0009")

    async def _insert_reg_event() -> None:
        conn = await _connect(db.migrator_url)
        try:
            await conn.execute("INSERT INTO core.auth_event (event) VALUES ('register_succeeded')")
        finally:
            await conn.close()

    asyncio.run(_insert_reg_event())
    with pytest.raises(Exception, match="auth_event_event_check"):
        command.downgrade(cfg, "-1")


def test_migration_0011_uncertain_review_roundtrip(
    migration_test_database: TestDatabase,
) -> None:
    db = migration_test_database
    cfg = alembic_config(db.migrator_url)
    command.upgrade(cfg, "head")

    async def _check_constraint() -> str | None:
        conn = await _connect(db.migrator_url)
        try:
            definition: str | None = await conn.fetchval(
                "SELECT pg_get_constraintdef(oid) FROM pg_constraint "
                "WHERE conrelid = 'core.human_review'::regclass "
                "AND conname = 'human_review_decision_check'"
            )
        finally:
            await conn.close()
        return definition

    cdef = asyncio.run(_check_constraint())
    assert cdef is not None
    assert "uncertain" in cdef

    # Empty table downgrades cleanly 0011 -> 0009 -> 0011.
    command.downgrade(cfg, "0009")
    downgraded = asyncio.run(_check_constraint())
    assert downgraded is not None
    assert "uncertain" not in downgraded
    command.upgrade(cfg, "0011")
    restored = asyncio.run(_check_constraint())
    assert restored is not None
    assert "uncertain" in restored


def test_migration_0012_video_frames_roundtrip(
    migration_test_database: TestDatabase,
) -> None:
    db = migration_test_database
    cfg = alembic_config(db.migrator_url)
    command.upgrade(cfg, "head")

    async def _cols() -> set[str]:
        conn = await _connect(db.migrator_url)
        try:
            rows = await conn.fetch(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_schema = 'core' AND table_name = 'media_asset'"
            )
            return {str(r[0]) for r in rows}
        finally:
            await conn.close()

    assert {"parent_media_id", "frame_index", "frame_timestamp_ms"} <= asyncio.run(_cols())
    command.downgrade(cfg, "0011")
    assert not ({"parent_media_id", "frame_index", "frame_timestamp_ms"} & asyncio.run(_cols()))
    command.upgrade(cfg, "head")
    assert {"parent_media_id", "frame_index", "frame_timestamp_ms"} <= asyncio.run(_cols())
