"""The dashboard summary (D-053) through HTTP as ``core_app``: exact counts, weekly figures in
the caller's time zone, tenant isolation, input checks and authentication."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.core.config import Settings
from app.core.db import Database
from app.core.tenancy import tenant_session
from tests.integration.authkit import Org, add_member, create_org, csrf, login, problem
from tests.integration.domainkit import admin_ctx, seed_domain

pytestmark = pytest.mark.integration


def url(org: uuid.UUID, tz: str | None = None) -> str:
    return f"/api/v1/orgs/{org}/dashboard" + (f"?tz={tz}" if tz else "")


async def _org(db: Database, settings: Settings, label: str) -> tuple[Org, uuid.UUID, str]:
    org = await create_org(db, label)
    admin = await add_member(db, settings, org, "org_admin")
    return org, admin.user_id, admin.email


async def _move_received(db: Database, org: uuid.UUID, admin: uuid.UUID, at: datetime) -> None:
    """Set every load of ``org`` to one received time (the API stamps ``now``)."""
    async with tenant_session(db, admin_ctx(org, admin)) as s:
        await s.execute(
            text("UPDATE core.incoming_load SET received_at = :at WHERE organization_id = :org"),
            {"at": at, "org": org},
        )


async def test_counts_are_exact_and_cover_every_status(
    api: TestClient, app_db: Database, auth_settings: Settings
) -> None:
    org, admin, email = await _org(app_db, auth_settings, "dash")
    for _ in range(3):
        await seed_domain(app_db, org.id, admin)  # one load, one project, two inspections each
    assert login(api, email).status_code == 200

    r = api.get(url(org.id, "UTC"))
    assert r.status_code == 200, r.text
    assert r.headers["cache-control"] == "private, max-age=15"
    body: dict[str, Any] = r.json()
    assert body["time_zone"] == "UTC"
    # Every status is present, zero or not, so the client never guesses a missing key.
    assert set(body["loads_by_status"]) == {
        "received",
        "inspecting",
        "reviewed",
        "accepted",
        "rejected",
    }
    assert sum(body["loads_by_status"].values()) == 3
    assert sum(body["loads_by_origin"].values()) == 3
    assert sum(body["projects_by_status"].values()) == 3
    assert sum(body["inspections_by_status"].values()) == 6
    assert body["loads_last_28_days"] == 3
    assert len(body["weeks"]) == 12
    assert body["weeks"][-1]["count"] == 3
    assert sum(sum(row) for row in body["heatmap"]) == 3
    assert [len(row) for row in body["heatmap"]] == [7, 7, 7, 7]


async def test_weeks_and_heatmap_use_the_requested_time_zone(
    api: TestClient, app_db: Database, auth_settings: Settings
) -> None:
    org, admin, email = await _org(app_db, auth_settings, "tz")
    await seed_domain(app_db, org.id, admin)
    # Sunday 20:00 UTC is already Monday 01:30 in India: a different week, day and part of day.
    sunday = date.today() - timedelta(days=(date.today().weekday() + 1) % 7 or 7)
    at = datetime(sunday.year, sunday.month, sunday.day, 20, 0, tzinfo=UTC)
    await _move_received(app_db, org.id, admin, at)
    assert login(api, email).status_code == 200

    utc = api.get(url(org.id, "UTC")).json()
    india = api.get(url(org.id, "Asia/Kolkata")).json()
    assert utc["heatmap"][3][6] == 1  # 18-24 on Sunday
    assert india["heatmap"][0][0] == 1  # 00-06 on Monday
    utc_week = next(w for w in utc["weeks"] if w["count"])["start"]
    india_week = next(w for w in india["weeks"] if w["count"])["start"]
    assert date.fromisoformat(india_week) - date.fromisoformat(utc_week) == timedelta(days=7)


async def test_another_organisations_rows_are_never_counted(
    api: TestClient, app_db: Database, auth_settings: Settings
) -> None:
    org_a, admin_a, _ = await _org(app_db, auth_settings, "a")
    org_b, _, email_b = await _org(app_db, auth_settings, "b")
    await seed_domain(app_db, org_a.id, admin_a)
    assert login(api, email_b).status_code == 200

    own = api.get(url(org_b.id)).json()
    assert sum(own["loads_by_status"].values()) == 0
    assert sum(own["inspections_by_status"].values()) == 0
    assert api.get(url(org_a.id)).status_code == 404  # not a member of A


async def test_time_zone_names_are_checked_and_old_aliases_accepted(
    api: TestClient, app_db: Database, auth_settings: Settings
) -> None:
    org, _, email = await _org(app_db, auth_settings, "tz-names")
    assert login(api, email).status_code == 200
    # Malformed input never reaches SQL.
    for tz in ("UTC';DROP TABLE x;--", "../etc/passwd", "a b"):
        r = api.get(url(org.id), params={"tz": tz})
        assert r.status_code == 422, tz
        assert problem(r)["code"] == "validation_failed"
    # The old name some browsers report means the current one.
    assert api.get(url(org.id), params={"tz": "Asia/Calcutta"}).json()["time_zone"] == (
        "Asia/Kolkata"
    )
    # A well-formed name the database does not know is counted in UTC, and says so.
    assert api.get(url(org.id), params={"tz": "Mars/Olympus"}).json()["time_zone"] == "UTC"


async def test_the_summary_requires_a_session(
    api: TestClient, app_db: Database, auth_settings: Settings
) -> None:
    org, _, _ = await _org(app_db, auth_settings, "anon")
    csrf(api)
    assert api.get(url(org.id)).status_code == 401
