"""Database rules of the Task 05 domain tables, tested as ``core_app`` with raw SQL.

These prove what holds even if application code is wrong: composite tenant
keys, the inspection subject rule, origin rules, append-only weighing and media
ownership. Data is created through ``core_app`` in its own tenant context
(the ``world`` fixture from ``test_rls``).
"""

from __future__ import annotations

import uuid
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.core.db import Database
from app.core.tenancy import TenantContext, tenant_session
from tests.integration.rlskit import (
    CHECK_VIOLATION,
    FOREIGN_KEY_VIOLATION,
    INSUFFICIENT_PRIVILEGE,
    World,
    expect_error,
)

pytestmark = pytest.mark.integration

UNIQUE_VIOLATION = "23505"
NOT_OPEN = "55000"  # object_not_in_prerequisite_state


async def run(db: Database, org: uuid.UUID, sql: str, params: dict[str, Any]) -> Any:
    async with tenant_session(db, TenantContext(org)) as s:
        result = await s.execute(text(sql), params)
        return result.first() if result.returns_rows else None  # type: ignore[attr-defined]


def media_key(org: uuid.UUID, media_id: uuid.UUID, ext: str = "jpg") -> str:
    return f"orgs/{org}/media/{media_id}/original.{ext}"


# ------------------------------------------------------ cross-tenant references


CROSS_TENANT_INSERTS = {
    "project -> B site": (
        "INSERT INTO core.project (organization_id, site_id, name) VALUES (:a, :b_site, 'x')"
    ),
    "building -> B project": (
        "INSERT INTO core.building (organization_id, project_id, name) VALUES (:a, :b_project, 'x')"
    ),
    "survey -> B building": (
        "INSERT INTO core.pre_demolition_survey (organization_id, building_id) "
        "VALUES (:a, :b_building)"
    ),
    "survey surveyor -> member of B only": (
        "INSERT INTO core.pre_demolition_survey (organization_id, building_id, surveyor_user_id) "
        "VALUES (:a, :a_building, :b_member)"
    ),
    "load -> B site": (
        "INSERT INTO core.incoming_load (organization_id, site_id, reference) "
        "VALUES (:a, :b_site, 'x-' || gen_random_uuid())"
    ),
    "load own-project origin -> B project": (
        "INSERT INTO core.incoming_load (organization_id, site_id, reference, origin_kind, "
        "origin_project_id) VALUES (:a, :a_site, 'x-' || gen_random_uuid(), 'own_project', "
        ":b_project)"
    ),
    "weighbridge -> B load": (
        "INSERT INTO core.weighbridge_record (organization_id, incoming_load_id, net_kg, "
        "entered_unit, measured_at) VALUES (:a, :b_load, 1, 'kg', now())"
    ),
    "weighbridge supersedes B record": (
        "INSERT INTO core.weighbridge_record (organization_id, incoming_load_id, net_kg, "
        "entered_unit, measured_at, supersedes_id, correction_reason) "
        "VALUES (:a, :a_load, 1, 'kg', now(), :b_weighbridge, 'typo')"
    ),
    "inspection -> B survey": (
        "INSERT INTO core.inspection (organization_id, context, pre_demolition_survey_id) "
        "VALUES (:a, 'pre_demolition', :b_survey)"
    ),
    "inspection -> B load": (
        "INSERT INTO core.inspection (organization_id, context, incoming_load_id) "
        "VALUES (:a, 'incoming_load', :b_load)"
    ),
    "media -> B inspection": (
        "INSERT INTO core.media_asset (id, organization_id, inspection_id, kind, storage_key, "
        "content_type, byte_size, upload_expires_at) VALUES (:mid, :a, :b_inspection, 'image', "
        ":key, 'image/jpeg', 1, now() + interval '1 day')"
    ),
    "media -> B load": (
        "INSERT INTO core.media_asset (id, organization_id, incoming_load_id, kind, storage_key, "
        "content_type, byte_size, upload_expires_at) VALUES (:mid, :a, :b_load, 'document', "
        ":key, 'application/pdf', 1, now() + interval '1 day')"
    ),
}


def _params(world: World) -> dict[str, Any]:
    a, b = world.a, world.b
    mid = uuid.uuid7()
    return {
        "a": a.org,
        "a_site": a.domain["site"],
        "a_building": a.domain["building"],
        "a_load": a.domain["incoming_load"],
        "b_site": b.domain["site"],
        "b_project": b.domain["project"],
        "b_building": b.domain["building"],
        "b_survey": b.domain["pre_demolition_survey"],
        "b_load": b.domain["incoming_load"],
        "b_weighbridge": b.domain["weighbridge_record"],
        "b_inspection": b.domain["inspection"],
        "b_member": b.member,
        "mid": mid,
        "key": media_key(a.org, mid),
    }


@pytest.mark.parametrize("case", list(CROSS_TENANT_INSERTS))
async def test_cross_tenant_references_are_rejected(
    app_db: Database, world: World, case: str
) -> None:
    sql = CROSS_TENANT_INSERTS[case]
    params = {k: v for k, v in _params(world).items() if f":{k}" in sql}
    await expect_error(
        app_db, sql, params, code=FOREIGN_KEY_VIOLATION, ctx=TenantContext(world.a.org)
    )


# --------------------------------------------------------- pre-demolition chain


async def test_survey_resolves_to_one_building_project_and_site(
    app_db: Database, world: World
) -> None:
    """A survey stores only its building; project and site follow from the
    composite keys, so they cannot disagree (and stay in one organisation)."""
    a = world.a
    row = await run(
        app_db,
        a.org,
        "SELECT b.id AS building, p.id AS project, s.id AS site, "
        "  count(DISTINCT (s.organization_id, p.organization_id, b.organization_id)) AS orgs "
        "FROM core.pre_demolition_survey v "
        "JOIN core.building b ON (b.organization_id, b.id) = (v.organization_id, v.building_id) "
        "JOIN core.project p ON (p.organization_id, p.id) = (b.organization_id, b.project_id) "
        "JOIN core.site s ON (s.organization_id, s.id) = (p.organization_id, p.site_id) "
        "WHERE v.id = :id GROUP BY 1, 2, 3",
        {"id": a.domain["pre_demolition_survey"]},
    )
    assert (row.building, row.project, row.site, row.orgs) == (
        a.domain["building"],
        a.domain["project"],
        a.domain["site"],
        1,
    )
    # And the parent of a building or a project cannot be moved afterwards.
    for sql in (
        "UPDATE core.building SET project_id = project_id WHERE id = :id",
        "UPDATE core.project SET site_id = site_id WHERE id = :id",
        "UPDATE core.pre_demolition_survey SET building_id = building_id WHERE id = :id",
    ):
        await expect_error(
            app_db,
            sql,
            {"id": uuid.uuid7()},
            code=INSUFFICIENT_PRIVILEGE,
            ctx=TenantContext(a.org),
        )


async def test_completed_survey_needs_a_completion_date(app_db: Database, world: World) -> None:
    await expect_error(
        app_db,
        "UPDATE core.pre_demolition_survey SET status = 'completed' WHERE id = :id",
        {"id": world.a.domain["pre_demolition_survey"]},
        code=CHECK_VIOLATION,
        ctx=TenantContext(world.a.org),
    )


# ------------------------------------------------------------------ load origin


async def test_external_origin_needs_no_foreign_key(app_db: Database, world: World) -> None:
    a = world.a
    row = await run(
        app_db,
        a.org,
        "INSERT INTO core.incoming_load (organization_id, site_id, reference, origin_kind, "
        "origin_org_name, origin_site_address, transport_document_no, vehicle_registration, "
        "declared_source_activity) VALUES (:a, :site, 'ext-' || gen_random_uuid(), 'external', "
        "'Other Builders Pvt Ltd', 'Plot 4, Sector 18', 'CH-1001', 'DL 1C AB 1234', 'demolition') "
        "RETURNING origin_project_id",
        {"a": a.org, "site": a.domain["site"]},
    )
    assert row.origin_project_id is None


async def test_own_project_origin_points_at_the_same_organisation(
    app_db: Database, world: World
) -> None:
    a = world.a
    row = await run(
        app_db,
        a.org,
        "INSERT INTO core.incoming_load (organization_id, site_id, reference, origin_kind, "
        "origin_project_id) VALUES (:a, :site, 'own-' || gen_random_uuid(), 'own_project', "
        ":project) RETURNING origin_project_id",
        {"a": a.org, "site": a.domain["site"], "project": a.domain["project"]},
    )
    assert row.origin_project_id == a.domain["project"]


@pytest.mark.parametrize(
    ("kind", "project"),
    [("own_project", False), ("external", True), ("unknown", True)],
)
async def test_origin_project_is_set_exactly_for_own_project(
    app_db: Database, world: World, kind: str, project: bool
) -> None:
    a = world.a
    await expect_error(
        app_db,
        "INSERT INTO core.incoming_load (organization_id, site_id, reference, origin_kind, "
        "origin_project_id) VALUES (:a, :site, 'o-' || gen_random_uuid(), :kind, :project)",
        {
            "a": a.org,
            "site": a.domain["site"],
            "kind": kind,
            "project": a.domain["project"] if project else None,
        },
        code=CHECK_VIOLATION,
        ctx=TenantContext(a.org),
    )


async def test_load_reference_is_unique_per_organisation(app_db: Database, world: World) -> None:
    a, b = world.a, world.b
    ref = f"dup-{uuid.uuid4().hex[:8]}"
    insert = (
        "INSERT INTO core.incoming_load (organization_id, site_id, reference) "
        "VALUES (:org, :site, :ref)"
    )
    await run(app_db, a.org, insert, {"org": a.org, "site": a.domain["site"], "ref": ref})
    # The same reference in another organisation is fine.
    await run(app_db, b.org, insert, {"org": b.org, "site": b.domain["site"], "ref": ref})
    await expect_error(
        app_db,
        insert,
        {"org": a.org, "site": a.domain["site"], "ref": ref},
        code=UNIQUE_VIOLATION,
        ctx=TenantContext(a.org),
    )


# ------------------------------------------------------------------ weighbridge


async def _weigh(db: Database, org: uuid.UUID, load: uuid.UUID, **values: Any) -> uuid.UUID:
    cols = {"net_kg": 1000, "entered_unit": "kg", **values}
    names = ", ".join(cols)
    marks = ", ".join(f":{c}" for c in cols)
    row = await run(
        db,
        org,
        f"INSERT INTO core.weighbridge_record (organization_id, incoming_load_id, measured_at, "
        f"{names}) VALUES (:org, :load, now(), {marks}) RETURNING id",
        {"org": org, "load": load, **cols},
    )
    record_id: uuid.UUID = row.id
    return record_id


async def test_weights_net_only_or_consistent_gross_and_tare(
    app_db: Database, world: World
) -> None:
    a = world.a
    load = a.domain["incoming_load"]
    await _weigh(app_db, a.org, load, net_kg=8200)  # net-only ticket
    await _weigh(app_db, a.org, load, gross_kg=20000, tare_kg=11800, net_kg=8200)
    for bad in (
        {"gross_kg": 20000, "tare_kg": 11800, "net_kg": 8000},  # net != gross - tare
        {"gross_kg": 20000, "net_kg": 8200},  # gross without tare
        {"tare_kg": 11800, "net_kg": 8200},  # tare without gross
        {"gross_kg": 11800, "tare_kg": 20000, "net_kg": -8200},  # tare above gross
        {"net_kg": 0},
        {"net_kg": 10, "entered_unit": "lb"},
    ):
        with pytest.raises(DBAPIError, match="check constraint"):
            await _weigh(app_db, a.org, load, **bad)


async def test_weighbridge_records_are_append_only(app_db: Database, world: World) -> None:
    a = world.a
    record = a.domain["weighbridge_record"]
    for sql in (
        "UPDATE core.weighbridge_record SET net_kg = 1 WHERE id = :id",
        "DELETE FROM core.weighbridge_record WHERE id = :id",
        "TRUNCATE core.weighbridge_record",
    ):
        await expect_error(
            app_db, sql, {"id": record}, code=INSUFFICIENT_PRIVILEGE, ctx=TenantContext(a.org)
        )


async def test_corrections_supersede_without_changing_history(
    app_db: Database, world: World
) -> None:
    a = world.a
    load = a.domain["incoming_load"]
    original = await _weigh(app_db, a.org, load, net_kg=9100, ticket_reference="WB-1")
    correction = await _weigh(
        app_db,
        a.org,
        load,
        net_kg=9010,
        ticket_reference="WB-1",
        supersedes_id=original,
        correction_reason="digits transposed",
    )
    rows = await run(
        app_db,
        a.org,
        "SELECT (SELECT net_kg FROM core.weighbridge_record WHERE id = :o) AS original, "
        "(SELECT supersedes_id FROM core.weighbridge_record WHERE id = :c) AS link",
        {"o": original, "c": correction},
    )
    assert (rows.original, rows.link) == (9100, original)

    # A record is superseded at most once.
    with pytest.raises(DBAPIError, match="weighbridge_record_superseded_once_key"):
        await _weigh(app_db, a.org, load, supersedes_id=original, correction_reason="second try")
    # A correction needs a reason, and a reason needs something to correct.
    with pytest.raises(DBAPIError, match="weighbridge_record_correction_reason"):
        await _weigh(app_db, a.org, load, supersedes_id=correction)
    with pytest.raises(DBAPIError, match="weighbridge_record_correction_reason"):
        await _weigh(app_db, a.org, load, correction_reason="nothing to correct")


async def test_correction_must_belong_to_the_same_load(app_db: Database, world: World) -> None:
    a = world.a
    other_load = (
        await run(
            app_db,
            a.org,
            "INSERT INTO core.incoming_load (organization_id, site_id, reference) "
            "VALUES (:org, :site, 'other-' || gen_random_uuid()) RETURNING id",
            {"org": a.org, "site": a.domain["site"]},
        )
    ).id
    with pytest.raises(DBAPIError, match="weighbridge_record_supersedes_fkey"):
        await _weigh(
            app_db,
            a.org,
            other_load,
            supersedes_id=a.domain["weighbridge_record"],
            correction_reason="wrong load",
        )


# ------------------------------------------------------------------- inspection

SUBJECT_CASES = {
    "no subject": ("pre_demolition", False, False),
    "both subjects": ("pre_demolition", True, True),
    "survey under load context": ("incoming_load", True, False),
    "load under survey context": ("pre_demolition", False, True),
}


@pytest.mark.parametrize("case", list(SUBJECT_CASES))
async def test_inspection_has_exactly_one_matching_subject(
    app_db: Database, world: World, case: str
) -> None:
    context, survey, load = SUBJECT_CASES[case]
    a = world.a
    await expect_error(
        app_db,
        "INSERT INTO core.inspection (organization_id, context, pre_demolition_survey_id, "
        "incoming_load_id) VALUES (:a, :ctx, :survey, :load)",
        {
            "a": a.org,
            "ctx": context,
            "survey": a.domain["pre_demolition_survey"] if survey else None,
            "load": a.domain["incoming_load"] if load else None,
        },
        code=CHECK_VIOLATION,
        ctx=TenantContext(a.org),
    )


async def test_many_inspections_per_subject(app_db: Database, world: World) -> None:
    a = world.a
    for level in ("Ground", "First", "Roof"):
        await run(
            app_db,
            a.org,
            "INSERT INTO core.inspection (organization_id, context, pre_demolition_survey_id, "
            "level) VALUES (:a, 'pre_demolition', :s, :level)",
            {"a": a.org, "s": a.domain["pre_demolition_survey"], "level": level},
        )
    count = (
        await run(
            app_db,
            a.org,
            "SELECT count(*) AS n FROM core.inspection WHERE pre_demolition_survey_id = :s",
            {"s": a.domain["pre_demolition_survey"]},
        )
    ).n
    assert count == 3


@pytest.mark.parametrize(
    "column", ["context", "pre_demolition_survey_id", "incoming_load_id", "organization_id"]
)
async def test_inspection_subject_cannot_change(
    app_db: Database, world: World, column: str
) -> None:
    await expect_error(
        app_db,
        f"UPDATE core.inspection SET {column} = {column} WHERE id = :id",
        {"id": world.a.domain["inspection"]},
        code=INSUFFICIENT_PRIVILEGE,
        ctx=TenantContext(world.a.org),
    )


@pytest.mark.parametrize(
    "sql",
    [
        "UPDATE core.inspection SET status = 'completed' WHERE id = :id",  # no completed_at
        "UPDATE core.inspection SET status = 'void', voided_at = now() WHERE id = :id",  # reason
    ],
)
async def test_inspection_status_fields_are_consistent(
    app_db: Database, world: World, sql: str
) -> None:
    await expect_error(
        app_db,
        sql,
        {"id": world.a.domain["inspection"]},
        code=CHECK_VIOLATION,
        ctx=TenantContext(world.a.org),
    )


# ------------------------------------------------------------------------ media


async def _media(
    db: Database,
    org: uuid.UUID,
    *,
    inspection: uuid.UUID | None = None,
    load: uuid.UUID | None = None,
    kind: str = "image",
    key_org: uuid.UUID | None = None,
) -> None:
    mid = uuid.uuid7()
    await run(
        db,
        org,
        "INSERT INTO core.media_asset (id, organization_id, inspection_id, incoming_load_id, "
        "kind, storage_key, content_type, byte_size, upload_expires_at) VALUES (:id, :org, :i, :l, "
        ":kind, :key, 'image/jpeg', 10, now() + interval '1 day')",
        {
            "id": mid,
            "org": org,
            "i": inspection,
            "l": load,
            "kind": kind,
            "key": media_key(key_org or org, mid),
        },
    )


async def test_media_has_exactly_one_owner(app_db: Database, world: World) -> None:
    a = world.a
    inspection, load = a.domain["inspection"], a.domain["incoming_load"]
    await _media(app_db, a.org, inspection=inspection)
    await _media(app_db, a.org, load=load, kind="document")
    with pytest.raises(DBAPIError, match="media_asset_single_owner"):
        await _media(app_db, a.org)
    with pytest.raises(DBAPIError, match="media_asset_single_owner"):
        await _media(app_db, a.org, inspection=inspection, load=load, kind="document")


@pytest.mark.parametrize("kind", ["image", "video"])
async def test_only_documents_attach_directly_to_a_load(
    app_db: Database, world: World, kind: str
) -> None:
    with pytest.raises(DBAPIError, match="media_asset_load_documents_only"):
        await _media(app_db, world.a.org, load=world.a.domain["incoming_load"], kind=kind)


async def test_storage_key_is_scoped_to_the_organisation_and_asset(
    app_db: Database, world: World
) -> None:
    with pytest.raises(DBAPIError, match="media_asset_storage_key_scoped"):
        await _media(
            app_db, world.a.org, inspection=world.a.domain["inspection"], key_org=world.b.org
        )


@pytest.mark.parametrize(
    "close",
    [
        "status = 'completed', completed_at = now()",
        "status = 'void', voided_at = now(), void_reason = 'wrong load'",
    ],
)
async def test_closed_inspections_accept_no_media(
    app_db: Database, world: World, close: str
) -> None:
    a = world.a
    inspection = (
        await run(
            app_db,
            a.org,
            "INSERT INTO core.inspection (organization_id, context, incoming_load_id) "
            "VALUES (:a, 'incoming_load', :l) RETURNING id",
            {"a": a.org, "l": a.domain["incoming_load"]},
        )
    ).id
    await _media(app_db, a.org, inspection=inspection)  # open: fine
    await run(
        app_db, a.org, f"UPDATE core.inspection SET {close} WHERE id = :id", {"id": inspection}
    )
    with pytest.raises(DBAPIError, match="not open"):
        await _media(app_db, a.org, inspection=inspection)


@pytest.mark.parametrize(
    "column", ["inspection_id", "incoming_load_id", "kind", "storage_key", "organization_id"]
)
async def test_media_owner_and_key_cannot_change(
    app_db: Database, world: World, column: str
) -> None:
    await expect_error(
        app_db,
        f"UPDATE core.media_asset SET {column} = {column} WHERE id = :id",
        {"id": world.a.domain["media_asset"]},
        code=INSUFFICIENT_PRIVILEGE,
        ctx=TenantContext(world.a.org),
    )


# ------------------------------------------------- RLS on writes (not just reads)

# One updatable column per table (core_app's column grants), set to a marker.
CROSS_TENANT_UPDATES = {
    "site": "name = 'hijacked'",
    "project": "status = 'archived'",
    "building": "name = 'hijacked'",
    "pre_demolition_survey": "summary = 'hijacked'",
    "incoming_load": "status = 'rejected'",
    "inspection": "location_note = 'hijacked'",
    "media_asset": "status = 'deleted'",
}


@pytest.mark.parametrize("table", list(CROSS_TENANT_UPDATES))
async def test_cannot_update_another_tenants_rows(
    app_db: Database, world: World, table: str
) -> None:
    """RLS USING hides B's row from A's UPDATE: nothing changes."""
    target = world.b.domain[table]
    assignment = CROSS_TENANT_UPDATES[table]
    async with tenant_session(app_db, TenantContext(world.a.org)) as s:
        result = await s.execute(
            text(f"UPDATE core.{table} SET {assignment} WHERE id = :id"), {"id": target}
        )
        assert result.rowcount == 0  # type: ignore[attr-defined]
    column = assignment.split(" = ", 1)[0]
    row = await run(
        app_db,
        world.b.org,
        f"SELECT {column} AS value FROM core.{table} WHERE id = :id",
        {"id": target},
    )
    assert row.value != assignment.split(" = ", 1)[1].strip("'")


# Rows that are valid for B in every other respect (B's own parents), written
# from A's context: only RLS WITH CHECK stops them (the foreign keys would pass).
CROSS_TENANT_ROWS = {
    "site": "INSERT INTO core.site (organization_id, name, kind) VALUES (:b, 'x', 'other')",
    "project": (
        "INSERT INTO core.project (organization_id, site_id, name) VALUES (:b, :b_site, 'x')"
    ),
    "building": (
        "INSERT INTO core.building (organization_id, project_id, name) VALUES (:b, :b_project, 'x')"
    ),
    "pre_demolition_survey": (
        "INSERT INTO core.pre_demolition_survey (organization_id, building_id) "
        "VALUES (:b, :b_building)"
    ),
    "incoming_load": (
        "INSERT INTO core.incoming_load (organization_id, site_id, reference) "
        "VALUES (:b, :b_site, 'x-' || gen_random_uuid())"
    ),
    "weighbridge_record": (
        "INSERT INTO core.weighbridge_record (organization_id, incoming_load_id, net_kg, "
        "entered_unit, measured_at) VALUES (:b, :b_load, 1, 'kg', now())"
    ),
    "inspection": (
        "INSERT INTO core.inspection (organization_id, context, incoming_load_id) "
        "VALUES (:b, 'incoming_load', :b_load)"
    ),
    "media_asset": (
        "INSERT INTO core.media_asset (id, organization_id, incoming_load_id, kind, storage_key, "
        "content_type, byte_size, upload_expires_at) VALUES (:mid, :b, :b_load, 'document', "
        ":b_key, 'application/pdf', 1, now() + interval '1 day')"
    ),
}


@pytest.mark.parametrize("table", list(CROSS_TENANT_ROWS))
async def test_cannot_insert_rows_into_another_tenant(
    app_db: Database, world: World, table: str
) -> None:
    b = world.b
    mid = uuid.uuid7()
    params = {
        "b": b.org,
        "b_site": b.domain["site"],
        "b_project": b.domain["project"],
        "b_building": b.domain["building"],
        "b_load": b.domain["incoming_load"],
        "mid": mid,
        "b_key": media_key(b.org, mid, "pdf"),
    }
    sql = CROSS_TENANT_ROWS[table]
    await expect_error(
        app_db,
        sql,
        {k: v for k, v in params.items() if f":{k}" in sql},
        code=INSUFFICIENT_PRIVILEGE,
        ctx=TenantContext(world.a.org),
    )


@pytest.mark.parametrize("table", list(CROSS_TENANT_UPDATES))
async def test_rows_cannot_move_to_another_tenant(
    app_db: Database, world: World, table: str
) -> None:
    await expect_error(
        app_db,
        f"UPDATE core.{table} SET organization_id = :b WHERE id = :id",
        {"b": world.b.org, "id": world.a.domain[table]},
        code=INSUFFICIENT_PRIVILEGE,
        ctx=TenantContext(world.a.org),
    )
