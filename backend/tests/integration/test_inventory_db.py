"""Component inventory rules, as ``core_app`` against PostgreSQL (Task 09, D-028).

Services are used for the normal flow; raw SQL checks that PostgreSQL refuses
what the services would also refuse. All detections here are test data.
"""

from __future__ import annotations

import asyncio
import uuid
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.core.errors import Conflict, NotFound, ValidationFailed
from app.core.tenancy import tenant_session
from app.modules.inspections import repository as inspections_repo
from app.modules.inventory.schemas import EvidenceCreate, ItemCreate, ItemUpdate, WithdrawRequest
from app.modules.inventory.service import (
    DetectionNotReviewed,
    EvidenceAlreadyLinked,
    ItemNotDraft,
    ItemWithdrawn,
    SurveyCompleted,
    SurveyHasDraftInventory,
)
from app.modules.places import repository as places_repo
from app.modules.places.schemas import SurveyStatusUpdate
from app.modules.places.service import PlacesService
from tests.integration.inferencekit import Rig, rows
from tests.integration.inventorykit import Detections, detections
from tests.integration.mediakit import Tenant

pytestmark = pytest.mark.integration


def from_prediction(prediction_id: uuid.UUID, **extra: Any) -> ItemCreate:
    return ItemCreate(source="reviewed_detection", prediction_id=prediction_id, **extra)


async def _refused(rig: Rig, t: Tenant, sql: str, **params: object) -> None:
    with pytest.raises(DBAPIError):
        async with tenant_session(rig.db, t.ctx) as s:
            await s.execute(text(sql), params)


async def _audit(rig: Rig, t: Tenant, entity: uuid.UUID) -> list[str]:
    found = await rows(
        rig.db,
        t.org.id,
        "SELECT action FROM core.audit_event WHERE entity_id = :e ORDER BY id",
        e=entity,
    )
    return [r.action for r in found]


# ------------------------------------------------------------- eligibility


async def test_an_accepted_detection_creates_a_draft_item(
    rig: Rig, two_orgs: tuple[Tenant, Tenant]
) -> None:
    t, _ = two_orgs
    d = await detections(rig, t)
    pred = d.predictions[0]
    review = await d.review(pred.id, "accepted")
    item = await d.inventory.create(
        t.ctx,
        d.survey,
        from_prediction(pred.id, condition="good", level="Ground", quantity=2),
        "rid-1",
    )
    assert (item.status, item.category, item.category_basis) == (
        "draft",
        pred.label_code,
        "ai_reviewed",
    )
    assert (item.taxonomy_id, item.taxonomy_version) == ("component-categories", "1")
    assert item.evidence_count == 1
    assert item.evidence is not None
    (ev,) = item.evidence
    assert (ev.role, ev.prediction_id, ev.human_review_id) == ("primary", pred.id, review)
    assert ev.media_asset_id == pred.media_asset_id
    assert await _audit(rig, t, item.id) == ["inventory_item.created"]


async def test_a_corrected_label_becomes_the_category(
    rig: Rig, two_orgs: tuple[Tenant, Tenant]
) -> None:
    t, _ = two_orgs
    d = await detections(rig, t)
    pred = d.predictions[0]
    label = "staircase" if pred.label_code != "staircase" else "window"
    await d.review(pred.id, "corrected", label)
    item = await d.inventory.create(t.ctx, d.survey, from_prediction(pred.id), None)
    assert item.category == label


async def test_only_accepted_or_corrected_detections_are_eligible(
    rig: Rig, two_orgs: tuple[Tenant, Tenant]
) -> None:
    t, _ = two_orgs
    d = await detections(rig, t)
    raw, rejected, flipped, *_ = d.predictions
    await d.review(rejected.id, "rejected")
    await d.review(flipped.id, "accepted")
    await d.review(flipped.id, "rejected")  # the CURRENT review is what counts
    for pred in (raw, rejected, flipped):
        with pytest.raises(DetectionNotReviewed):
            await d.inventory.create(t.ctx, d.survey, from_prediction(pred.id), None)
    await d.review(flipped.id, "accepted")  # reviews append: accepted again is current
    assert (
        await d.inventory.create(t.ctx, d.survey, from_prediction(flipped.id), None)
    ).evidence_count == 1
    (n,) = await rows(rig.db, t.org.id, "SELECT count(*) AS n FROM core.component_inventory_item")
    assert n.n == 1  # the refusals left nothing behind


async def test_postgresql_refuses_unreviewed_rejected_and_stale_evidence(
    rig: Rig, two_orgs: tuple[Tenant, Tenant]
) -> None:
    t, _ = two_orgs
    d = await detections(rig, t)
    item = await d.inventory.create(
        t.ctx, d.survey, ItemCreate(source="manual", category="door"), None
    )
    raw, rejected, stale, *_ = d.predictions
    rejected_review = await d.review(rejected.id, "rejected")
    old = await d.review(stale.id, "accepted")
    await d.review(stale.id, "rejected")
    sql = (
        "INSERT INTO core.component_evidence (organization_id, component_inventory_item_id, "
        "media_asset_id, prediction_id, human_review_id, role, created_by) "
        "VALUES (:org, :item, :media, :pred, :review, 'supporting', :user)"
    )
    for pred, review in ((raw, None), (rejected, rejected_review), (stale, old)):
        await _refused(
            rig,
            t,
            sql,
            org=t.org.id,
            item=item.id,
            media=pred.media_asset_id,
            pred=pred.id,
            review=review,
            user=t.admin.user_id,
        )


async def test_only_components_can_be_evidence(rig: Rig, two_orgs: tuple[Tenant, Tenant]) -> None:
    """A material region from an incoming-load run is not a component."""
    t, _ = two_orgs
    d = await detections(rig, t)
    media = await rig.images(t, 3, t.domain.load_inspection)
    run = await rig.start(t, t.domain.load_inspection, media)
    await rig.run_all()
    (region, *_) = [
        r
        for r in await rows(
            rig.db, t.org.id, "SELECT * FROM core.prediction WHERE model_run_id = :r", r=run.id
        )
        if r.type == "region"
    ]
    await d.review(region.id, "accepted")
    with pytest.raises(ValidationFailed):  # another inspection's detection, and not a component
        await d.inventory.create(t.ctx, d.survey, from_prediction(region.id), None)


async def test_a_detection_supports_one_active_item(
    rig: Rig, two_orgs: tuple[Tenant, Tenant]
) -> None:
    t, _ = two_orgs
    d = await detections(rig, t)
    pred = d.predictions[0]
    await d.review(pred.id, "accepted")
    first = await d.inventory.create(t.ctx, d.survey, from_prediction(pred.id), None)
    with pytest.raises(EvidenceAlreadyLinked):
        await d.inventory.create(t.ctx, d.survey, from_prediction(pred.id), None)
    with pytest.raises(EvidenceAlreadyLinked):  # the same evidence twice on one item
        await d.inventory.add_evidence(t.ctx, first.id, EvidenceCreate(prediction_id=pred.id), None)
    await d.inventory.withdraw(t.ctx, first.id, WithdrawRequest(reason="duplicate"), None)
    again = await d.inventory.create(t.ctx, d.survey, from_prediction(pred.id), None)
    assert again.id != first.id  # withdrawing released the detection


async def test_concurrent_creates_from_one_detection_make_one_item(
    rig: Rig, two_orgs: tuple[Tenant, Tenant]
) -> None:
    t, _ = two_orgs
    d = await detections(rig, t)
    pred = d.predictions[0]
    await d.review(pred.id, "accepted")
    results = await asyncio.gather(
        *(d.inventory.create(t.ctx, d.survey, from_prediction(pred.id), None) for _ in range(4)),
        return_exceptions=True,
    )
    assert sum(not isinstance(r, BaseException) for r in results) == 1
    assert all(
        isinstance(r, EvidenceAlreadyLinked) for r in results if isinstance(r, BaseException)
    )


# ------------------------------------------------------- evidence and photos


async def test_one_component_with_several_photographs(
    rig: Rig, two_orgs: tuple[Tenant, Tenant]
) -> None:
    t, _ = two_orgs
    d = await detections(rig, t)
    first = d.predictions[0]
    other_media = [m for m in d.media if m != first.media_asset_id]
    await d.review(first.id, "accepted")
    item = await d.inventory.create(
        t.ctx, d.survey, from_prediction(first.id, media_asset_ids=other_media[:1]), None
    )
    assert item.evidence_count == 2
    item = await d.inventory.add_evidence(
        t.ctx, item.id, EvidenceCreate(media_asset_id=other_media[1]), None
    )
    assert item.evidence is not None
    assert {e.role for e in item.evidence} == {"primary", "supporting"}
    assert sorted(e.media_asset_id for e in item.evidence) == sorted(
        [first.media_asset_id, *other_media[:2]]
    )
    with pytest.raises(EvidenceAlreadyLinked):
        await d.inventory.add_evidence(
            t.ctx, item.id, EvidenceCreate(media_asset_id=other_media[1]), None
        )
    # a second reviewed detection of the same kind, in another photograph
    same = [
        p
        for p in d.predictions
        if p.label_code == first.label_code
        and p.id != first.id
        and p.media_asset_id != first.media_asset_id
    ]
    if same:
        await d.review(same[0].id, "accepted")
        item = await d.inventory.add_evidence(
            t.ctx, item.id, EvidenceCreate(prediction_id=same[0].id), None
        )
        assert item.evidence_count == 4
    other_kind = next(p for p in d.predictions if p.label_code != first.label_code)
    await d.review(other_kind.id, "accepted")
    with pytest.raises(ValidationFailed):  # a different component is another item
        await d.inventory.add_evidence(
            t.ctx, item.id, EvidenceCreate(prediction_id=other_kind.id), None
        )
    assert "inventory_item.evidence_added" in await _audit(rig, t, item.id)


async def test_evidence_must_belong_to_the_survey(
    rig: Rig, two_orgs: tuple[Tenant, Tenant]
) -> None:
    t, b = two_orgs
    d = await detections(rig, t)
    (elsewhere,) = await rig.images(t, 1, t.domain.load_inspection)  # a load's photo
    with pytest.raises(ValidationFailed):
        await d.inventory.create(
            t.ctx,
            d.survey,
            ItemCreate(source="manual", category="door", media_asset_ids=[elsewhere]),
            None,
        )
    item = await d.inventory.create(
        t.ctx, d.survey, ItemCreate(source="manual", category="door"), None
    )
    await _refused(
        rig,
        t,
        "INSERT INTO core.component_evidence (organization_id, component_inventory_item_id, "
        "media_asset_id, role, created_by) VALUES (:org, :item, :media, 'supporting', :user)",
        org=t.org.id,
        item=item.id,
        media=elsewhere,
        user=t.admin.user_id,
    )
    # another survey of the same organisation (seeded historically)
    other_survey_id = await _fresh_survey(rig, t)
    other = await d.inventory.create(
        t.ctx, other_survey_id, ItemCreate(source="manual", category="door"), None
    )
    with pytest.raises(ValidationFailed):
        await d.inventory.add_evidence(
            t.ctx, other.id, EvidenceCreate(media_asset_id=d.media[0]), None
        )
    # another organisation can see none of it
    with pytest.raises(NotFound):
        await d.inventory.get(b.ctx, item.id)
    with pytest.raises(NotFound):
        await d.inventory.create(
            b.ctx, d.survey, ItemCreate(source="manual", category="door"), None
        )


async def test_postgresql_rejects_cross_tenant_references(
    rig: Rig, two_orgs: tuple[Tenant, Tenant]
) -> None:
    t, b = two_orgs
    d = await detections(rig, t)
    item = await d.inventory.create(
        t.ctx,
        d.survey,
        ItemCreate(source="manual", category="door", media_asset_ids=d.media[:1]),
        None,
    )
    # b writing about a's survey, item or media: RLS and composite keys refuse every route.
    await _refused(
        rig,
        b,
        "INSERT INTO core.component_inventory_item (organization_id, pre_demolition_survey_id, "
        "category, taxonomy_id, taxonomy_version, category_basis, created_by) "
        "VALUES (:org, :survey, 'door', 'component-categories', '1', 'manual', :user)",
        org=b.org.id,
        survey=d.survey,
        user=b.admin.user_id,
    )
    await _refused(
        rig,
        b,
        "INSERT INTO core.component_evidence (organization_id, component_inventory_item_id, "
        "media_asset_id, role, created_by) VALUES (:org, :item, :media, 'supporting', :user)",
        org=b.org.id,
        item=item.id,
        media=d.media[0],
        user=b.admin.user_id,
    )
    await _refused(
        rig,
        b,
        "INSERT INTO core.component_inventory_item (organization_id, pre_demolition_survey_id, "
        "category, taxonomy_id, taxonomy_version, category_basis, created_by) "
        "VALUES (:org, :survey, 'door', 'component-categories', '1', 'manual', :user)",
        org=t.org.id,
        survey=d.survey,
        user=b.admin.user_id,  # a's organisation, b's session
    )
    for table in ("component_inventory_item", "component_evidence"):
        assert (await rows(rig.db, b.org.id, f"SELECT count(*) AS n FROM core.{table}"))[0].n == 0
        assert (await rows(rig.db, t.org.id, f"SELECT count(*) AS n FROM core.{table}"))[0].n > 0
        await _refused(rig, t, f"DELETE FROM core.{table}")
        await _refused(rig, t, f"TRUNCATE core.{table}")
    await _refused(rig, t, "UPDATE core.component_evidence SET role = 'supporting'")


# ------------------------------------------------------------- lifecycle


async def test_manual_items_edit_confirm_withdraw_and_audit(
    rig: Rig, two_orgs: tuple[Tenant, Tenant]
) -> None:
    t, _ = two_orgs
    d = await detections(rig, t)
    with pytest.raises(ValidationFailed):
        await d.inventory.create(
            t.ctx, d.survey, ItemCreate(source="manual", category="spaceship"), None
        )
    item = await d.inventory.create(
        t.ctx,
        d.survey,
        ItemCreate(source="manual", category="radiator", media_asset_ids=d.media[:2]),
        None,
    )
    assert item.category_basis == "manual"
    assert item.evidence_count == 2
    assert item.evidence is not None
    assert [e.role for e in item.evidence] == [
        "primary",
        "supporting",
    ]

    edited = await d.inventory.update(
        t.ctx,
        item.id,
        ItemUpdate(
            condition="fair",
            reuse_potential="reusable_after_repair",
            width_mm=Decimal(600),
            height_mm=Decimal(900),
            dimension_basis="measured",
            zone_or_room="Kitchen",
        ),
        None,
    )
    assert (edited.condition, edited.zone_or_room, edited.dimension_basis) == (
        "fair",
        "Kitchen",
        "measured",
    )
    with pytest.raises(ValidationFailed):  # dimensions need a basis
        await d.inventory.update(t.ctx, item.id, ItemUpdate(dimension_basis=None), None)

    confirmed = await d.inventory.confirm(t.ctx, item.id, None)
    assert confirmed.status == "confirmed"
    assert confirmed.confirmed_by == t.admin.user_id
    with pytest.raises(ItemNotDraft):
        await d.inventory.confirm(t.ctx, item.id, None)
    still = await d.inventory.update(t.ctx, item.id, ItemUpdate(condition="good"), None)
    assert still.status == "confirmed"
    assert still.condition == "good"

    withdrawn = await d.inventory.withdraw(
        t.ctx, item.id, WithdrawRequest(reason="not in the building"), None
    )
    assert withdrawn.status == "withdrawn"
    assert withdrawn.withdraw_reason
    with pytest.raises(ItemWithdrawn):
        await d.inventory.update(t.ctx, item.id, ItemUpdate(condition="poor"), None)
    with pytest.raises(ItemWithdrawn):
        await d.inventory.withdraw(t.ctx, item.id, WithdrawRequest(reason="again"), None)
    with pytest.raises(ItemWithdrawn):
        await d.inventory.add_evidence(
            t.ctx, item.id, EvidenceCreate(media_asset_id=d.media[3]), None
        )
    assert await _audit(rig, t, item.id) == [
        "inventory_item.created",
        "inventory_item.updated",
        "inventory_item.confirmed",
        "inventory_item.updated",
        "inventory_item.withdrawn",
    ]
    # the database keeps identity, provenance and the final state fixed
    await _refused(
        rig,
        t,
        "UPDATE core.component_inventory_item SET category = 'door' WHERE id = :i",
        i=item.id,
    )
    await _refused(
        rig, t, "UPDATE core.component_inventory_item SET status = 'draft' WHERE id = :i", i=item.id
    )


async def test_a_draft_cannot_be_reopened_or_confirmed_items_unconfirmed(
    rig: Rig, two_orgs: tuple[Tenant, Tenant]
) -> None:
    t, _ = two_orgs
    d = await detections(rig, t)
    item = await d.inventory.create(
        t.ctx, d.survey, ItemCreate(source="manual", category="door"), None
    )
    await d.inventory.confirm(t.ctx, item.id, None)
    await _refused(
        rig,
        t,
        "UPDATE core.component_inventory_item SET status = 'draft', confirmed_at = NULL, "
        "confirmed_by = NULL WHERE id = :i",
        i=item.id,
    )
    await _refused(
        rig,
        t,
        "UPDATE core.component_inventory_item SET confirmed_at = now() WHERE id = :i",
        i=item.id,
    )


async def test_history_is_never_rewritten(rig: Rig, two_orgs: tuple[Tenant, Tenant]) -> None:
    t, _ = two_orgs
    d = await detections(rig, t)
    pred = d.predictions[0]
    await d.review(pred.id, "accepted")
    snapshot_sql = (
        "SELECT (SELECT jsonb_agg(to_jsonb(p) ORDER BY p.id) FROM core.prediction p) AS p, "
        "(SELECT jsonb_agg(to_jsonb(h) ORDER BY h.id) FROM core.human_review h) AS h"
    )
    before = (await rows(rig.db, t.org.id, snapshot_sql))[0]
    item = await d.inventory.create(t.ctx, d.survey, from_prediction(pred.id), None)
    await d.inventory.update(t.ctx, item.id, ItemUpdate(condition="poor"), None)
    await d.inventory.confirm(t.ctx, item.id, None)
    await d.inventory.withdraw(t.ctx, item.id, WithdrawRequest(reason="test"), None)
    after = (await rows(rig.db, t.org.id, snapshot_sql))[0]
    assert (before.p, before.h) == (after.p, after.h)


# ------------------------------------------------------- survey completion


async def test_drafts_block_survey_completion(rig: Rig, two_orgs: tuple[Tenant, Tenant]) -> None:
    t, _ = two_orgs
    d = await detections(rig, t)
    places = PlacesService(rig.db)
    done = SurveyStatusUpdate(status="completed")
    a = await d.inventory.create(
        t.ctx, d.survey, ItemCreate(source="manual", category="door"), None
    )
    b = await d.inventory.create(
        t.ctx, d.survey, ItemCreate(source="manual", category="window"), None
    )
    with pytest.raises(SurveyHasDraftInventory):
        await places.change_survey_status(t.ctx, d.survey, done, None)
    await d.inventory.confirm(t.ctx, a.id, None)
    with pytest.raises(SurveyHasDraftInventory):  # one draft is still enough
        await places.change_survey_status(t.ctx, d.survey, done, None)
    await d.inventory.withdraw(
        t.ctx, b.id, WithdrawRequest(reason="duplicate"), None
    )  # withdrawn drafts don't block
    assert (await places.change_survey_status(t.ctx, d.survey, done, None)).status == "completed"

    # the completed survey's inventory is frozen, in the services and in PostgreSQL
    with pytest.raises(SurveyCompleted):
        await d.inventory.create(
            t.ctx, d.survey, ItemCreate(source="manual", category="door"), None
        )
    with pytest.raises(SurveyCompleted):
        await d.inventory.update(t.ctx, a.id, ItemUpdate(condition="poor"), None)
    await _refused(
        rig, t, "UPDATE core.component_inventory_item SET condition = 'poor' WHERE id = :i", i=a.id
    )
    await _refused(
        rig,
        t,
        "INSERT INTO core.component_inventory_item (organization_id, pre_demolition_survey_id, "
        "category, taxonomy_id, taxonomy_version, category_basis, created_by) "
        "VALUES (:org, :survey, 'door', 'component-categories', '1', 'manual', :user)",
        org=t.org.id,
        survey=d.survey,
        user=t.admin.user_id,
    )


async def test_postgresql_refuses_completion_with_a_draft(
    rig: Rig, two_orgs: tuple[Tenant, Tenant]
) -> None:
    t, _ = two_orgs
    d = await detections(rig, t)
    await d.inventory.create(t.ctx, d.survey, ItemCreate(source="manual", category="door"), None)
    await _refused(
        rig,
        t,
        "UPDATE core.pre_demolition_survey SET status = 'completed', completed_on = current_date "
        "WHERE id = :s",
        s=d.survey,
    )


async def _fresh_survey(rig: Rig, t: Tenant) -> uuid.UUID:
    async with tenant_session(rig.db, t.ctx) as s:
        survey_id = await places_repo.insert_survey(
            s,
            t.org.id,
            {
                "id": uuid.uuid7(),
                "building_id": t.domain.building,
                "surveyor_user_id": None,
                "surveyor_name": None,
                "started_on": None,
                "summary": None,
                "created_by": t.admin.user_id,
            },
        )
        await inspections_repo.insert_inspection(
            s,
            t.org.id,
            {
                "id": uuid.uuid7(),
                "context": "pre_demolition",
                "survey_id": survey_id,
                "load_id": None,
                "level": None,
                "zone_or_room": None,
                "location_note": None,
                "created_by": t.admin.user_id,
            },
        )
        await places_repo.set_survey_status(s, t.org.id, survey_id, "in_progress")
    return survey_id


async def test_a_draft_in_flight_blocks_completion_until_it_commits(
    rig: Rig, two_orgs: tuple[Tenant, Tenant]
) -> None:
    """Deterministic race: an uncommitted draft must be seen by the completion."""
    t, _ = two_orgs
    survey = await _fresh_survey(rig, t)
    places = PlacesService(rig.db)
    async with tenant_session(rig.db, t.ctx) as writer:
        await writer.execute(
            text(
                "INSERT INTO core.component_inventory_item (organization_id, "
                "pre_demolition_survey_id, category, taxonomy_id, taxonomy_version, "
                "category_basis, created_by) VALUES (:org, :s, 'door', 'component-categories', "
                "'1', 'manual', :u)"
            ),
            {"org": t.org.id, "s": survey, "u": t.admin.user_id},
        )
        completing = asyncio.create_task(
            places.change_survey_status(t.ctx, survey, SurveyStatusUpdate(status="completed"), None)
        )
        await asyncio.sleep(0.5)
        assert not completing.done()  # waiting for the writer's share lock on the survey
    with pytest.raises(SurveyHasDraftInventory):  # and, once it commits, sees the draft
        await asyncio.wait_for(completing, 10)


async def test_completion_and_item_creation_race(rig: Rig, two_orgs: tuple[Tenant, Tenant]) -> None:
    t, _ = two_orgs
    inventory = Detections(rig, t, uuid.uuid4(), uuid.uuid4(), [], []).inventory
    places = PlacesService(rig.db)
    for _ in range(6):
        survey = await _fresh_survey(rig, t)
        results = await asyncio.gather(
            places.change_survey_status(
                t.ctx, survey, SurveyStatusUpdate(status="completed"), None
            ),
            inventory.create(t.ctx, survey, ItemCreate(source="manual", category="door"), None),
            return_exceptions=True,
        )
        assert not any(
            isinstance(r, BaseException) and not isinstance(r, Conflict) for r in results
        ), results
        (state,) = await rows(
            rig.db,
            t.org.id,
            "SELECT v.status, (SELECT count(*) FROM core.component_inventory_item i "
            "WHERE i.pre_demolition_survey_id = v.id AND i.status = 'draft') AS drafts "
            "FROM core.pre_demolition_survey v WHERE v.id = :s",
            s=survey,
        )
        assert not (state.status == "completed" and state.drafts), "completed with a draft item"
