"""Component inventory rules (DATABASE.md §4.6, DATA_FLOW.md §7, D-028).

Inventory creation is always an explicit human action. A prediction can
support an item only through its **current** review, and only when that
review is ``accepted`` or ``corrected``; raw, rejected and unreviewed
predictions are refused. PostgreSQL enforces the same rules (migration
``0007``), so a racing review cannot slip past this service.

Locking: every write takes the survey row ``FOR SHARE`` first (completing a
survey takes it ``FOR UPDATE``), then locks the item it changes. Nothing here
waits on object storage or inference.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from sqlalchemy import RowMapping, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import record_audit
from app.core.db import Database
from app.core.db_errors import sqlstate
from app.core.errors import Conflict, NotFound, ValidationFailed
from app.core.logging import get_logger
from app.core.pagination import Page, page
from app.core.tenancy import TenantContext, tenant_session
from app.modules.identity.permissions import Permission, authorize
from app.modules.inference import catalog
from app.modules.inventory.schemas import (
    EvidenceCreate,
    EvidenceOut,
    ItemCreate,
    ItemOut,
    ItemUpdate,
    WithdrawRequest,
)

log = get_logger("app.inventory")

ELIGIBLE_DECISIONS = ("accepted", "corrected")
_CONTEXT = "pre_demolition"

_ITEM = (
    "i.id, i.pre_demolition_survey_id AS survey_id, i.status, i.category, i.category_basis, "
    "i.taxonomy_id, i.taxonomy_version, i.subcategory, i.primary_material, i.description, "
    "i.quantity, i.unit, i.level, i.zone_or_room, i.location_note, i.condition, "
    "i.reuse_potential, i.width_mm, i.height_mm, i.depth_mm, i.dimension_basis, "
    "(SELECT count(*) FROM core.component_evidence e "
    " WHERE e.organization_id = i.organization_id AND e.component_inventory_item_id = i.id)"
    " AS evidence_count, "
    "i.created_by, i.confirmed_by, i.confirmed_at, i.withdrawn_at, i.withdraw_reason, "
    "i.created_at, i.updated_at"
)
_EDITABLE = (
    "subcategory",
    "primary_material",
    "description",
    "quantity",
    "unit",
    "level",
    "zone_or_room",
    "location_note",
    "condition",
    "reuse_potential",
    "width_mm",
    "height_mm",
    "depth_mm",
    "dimension_basis",
)
_LATEST_REVIEW = (
    "LEFT JOIN LATERAL (SELECT h.id, h.decision, h.corrected_label_code "
    "FROM core.human_review h WHERE h.organization_id = p.organization_id "
    "AND h.prediction_id = p.id ORDER BY h.created_at DESC, h.id DESC LIMIT 1) rv ON true"
)


class SurveyCompleted(Conflict):
    code = "survey_completed"


class SurveyHasDraftInventory(Conflict):
    code = "survey_has_draft_inventory"


class ItemNotDraft(Conflict):
    code = "inventory_item_not_draft"


class ItemWithdrawn(Conflict):
    code = "inventory_item_withdrawn"


class EvidenceAlreadyLinked(Conflict):
    code = "evidence_already_linked"


class DetectionNotReviewed(ValidationFailed):
    code = "detection_not_reviewed"


def _invalid(field: str, message: str, code: type[ValidationFailed] | None = None) -> Exception:
    cls = code or ValidationFailed
    return cls(message, errors=[{"field": field, "message": message}])


@contextmanager
def _database_rules() -> Iterator[None]:
    """Turn a rule PostgreSQL enforced (a race the checks above lost) into a problem."""
    try:
        yield
    except DBAPIError as exc:
        state = sqlstate(exc)
        if state == "23505":
            raise EvidenceAlreadyLinked("That evidence is already linked.") from exc
        if state == "23514":
            raise ValidationFailed("The inventory rules refuse this change.") from exc
        if state == "55000":
            raise Conflict("The inventory cannot change in its current state.") from exc
        raise


def _evidence_out(row: RowMapping) -> EvidenceOut:
    return EvidenceOut(
        id=row["id"],
        media_asset_id=row["media_asset_id"],
        prediction_id=row["prediction_id"],
        human_review_id=row["human_review_id"],
        role=row["role"],
        created_by=row["created_by"],
        created_at=row["created_at"],
    )


def _item_out(row: RowMapping, evidence: list[RowMapping] | None = None) -> ItemOut:
    values = dict(row)
    values["evidence_count"] = int(values["evidence_count"])
    if evidence is not None:
        values["evidence"] = [_evidence_out(e) for e in evidence]
    return ItemOut.model_validate(values)


async def count_drafts(s: AsyncSession, org: uuid.UUID, survey_id: uuid.UUID) -> int:
    row = (
        await s.execute(
            text(
                "SELECT count(*) AS n FROM core.component_inventory_item "
                "WHERE organization_id = :org AND pre_demolition_survey_id = :s "
                "AND status = 'draft'"
            ),
            {"org": org, "s": survey_id},
        )
    ).one()
    return int(row.n)


class InventoryService:
    def __init__(self, db: Database) -> None:
        self.db = db

    # ------------------------------------------------------------ create

    async def create(
        self, ctx: TenantContext, survey_id: uuid.UUID, body: ItemCreate, rid: str | None
    ) -> ItemOut:
        authorize(ctx, Permission.INVENTORY_WRITE)
        spec = catalog.for_inspection(_CONTEXT)
        with _database_rules():
            async with tenant_session(self.db, ctx) as s:
                await self._lock_survey(s, ctx, survey_id)
                primary: dict[str, Any]
                if body.source == "manual":
                    assert body.category is not None
                    if body.category not in spec.labels:
                        raise _invalid("category", "unknown category in the component taxonomy")
                    category = body.category
                    primary = {}
                else:
                    category, primary = await self._detection_evidence(
                        s, ctx, survey_id, body.prediction_id, body.review_id, spec
                    )
                photos = [m for m in body.media_asset_ids if m != primary.get("media_asset_id")]
                for media_id in photos:
                    await self._check_media(s, ctx, survey_id, media_id, "media_asset_ids")
                item_id = uuid.uuid7()
                values = body.model_dump(include=set(_EDITABLE))
                await s.execute(
                    text(
                        "INSERT INTO core.component_inventory_item (id, organization_id, "
                        "pre_demolition_survey_id, category, taxonomy_id, taxonomy_version, "
                        "category_basis, created_by, "
                        + ", ".join(_EDITABLE)
                        + ") VALUES (:id, :org, :survey, :category, :tax, :taxv, :basis, :user, "
                        + ", ".join(f":{c}" for c in _EDITABLE)
                        + ")"
                    ),
                    {
                        "id": item_id,
                        "org": ctx.org_id,
                        "survey": survey_id,
                        "category": category,
                        "tax": spec.taxonomy_id,
                        "taxv": spec.taxonomy_version,
                        "basis": "ai_reviewed" if body.source == "reviewed_detection" else "manual",
                        "user": ctx.user_id,
                        **values,
                    },
                )
                linked = 0
                first = True
                if primary:
                    await self._insert_evidence(s, ctx, item_id, "primary", **primary)
                    linked += 1
                    first = False
                for media_id in photos:
                    role = "primary" if first else "supporting"
                    first = False
                    await self._insert_evidence(
                        s,
                        ctx,
                        item_id,
                        role,
                        media_asset_id=media_id,
                        prediction_id=None,
                        human_review_id=None,
                    )
                    linked += 1
                await record_audit(
                    s,
                    ctx,
                    action="inventory_item.created",
                    entity_type="component_inventory_item",
                    entity_id=item_id,
                    changes={
                        "survey_id": str(survey_id),
                        "category": category,
                        "category_basis": "ai_reviewed"
                        if body.source == "reviewed_detection"
                        else "manual",
                        "evidence": linked,
                    },
                    request_id=rid,
                )
                log.info("inventory_item.created", item_id=str(item_id), evidence=linked)
                return await self._out(s, ctx, item_id)

    # --------------------------------------------------------- evidence

    async def add_evidence(
        self, ctx: TenantContext, item_id: uuid.UUID, body: EvidenceCreate, rid: str | None
    ) -> ItemOut:
        authorize(ctx, Permission.INVENTORY_WRITE)
        spec = catalog.for_inspection(_CONTEXT)
        with _database_rules():
            async with tenant_session(self.db, ctx) as s:
                survey_id = await self._survey_of(s, ctx, item_id)
                await self._lock_survey(s, ctx, survey_id)
                item = await self._lock_item(s, ctx, item_id)
                if item["status"] == "withdrawn":
                    raise ItemWithdrawn("The inventory item is withdrawn.")
                if body.media_asset_id is not None:
                    await self._check_media(
                        s, ctx, survey_id, body.media_asset_id, "media_asset_id"
                    )
                    ref: dict[str, Any] = {
                        "media_asset_id": body.media_asset_id,
                        "prediction_id": None,
                        "human_review_id": None,
                    }
                else:
                    category, ref = await self._detection_evidence(
                        s, ctx, survey_id, body.prediction_id, body.review_id, spec
                    )
                    if category != item["category"]:
                        raise _invalid(
                            "prediction_id" if body.prediction_id else "review_id",
                            f"the detection is a {category}, the item is a {item['category']}",
                        )
                if await self._already_linked(s, ctx, item_id, ref):
                    raise EvidenceAlreadyLinked("That evidence is already linked to this item.")
                if body.role == "primary" and await self._has_primary(s, ctx, item_id):
                    raise Conflict("The item already has primary evidence.")
                await self._insert_evidence(s, ctx, item_id, body.role, **ref)
                await s.execute(
                    text(
                        "UPDATE core.component_inventory_item SET updated_at = now() "
                        "WHERE organization_id = :org AND id = :id"
                    ),
                    {"org": ctx.org_id, "id": item_id},
                )
                await record_audit(
                    s,
                    ctx,
                    action="inventory_item.evidence_added",
                    entity_type="component_inventory_item",
                    entity_id=item_id,
                    changes={
                        "media_asset_id": str(ref["media_asset_id"]),
                        "prediction_id": str(ref["prediction_id"])
                        if ref["prediction_id"]
                        else None,
                        "role": body.role,
                    },
                    request_id=rid,
                )
                return await self._out(s, ctx, item_id)

    # ------------------------------------------------------ edit, confirm

    async def update(
        self, ctx: TenantContext, item_id: uuid.UUID, body: ItemUpdate, rid: str | None
    ) -> ItemOut:
        authorize(ctx, Permission.INVENTORY_WRITE)
        changes = {k: getattr(body, k) for k in body.model_fields_set}
        with _database_rules():
            async with tenant_session(self.db, ctx) as s:
                survey_id = await self._survey_of(s, ctx, item_id)
                await self._lock_survey(s, ctx, survey_id)
                item = await self._lock_item(s, ctx, item_id)
                if item["status"] == "withdrawn":
                    raise ItemWithdrawn("The inventory item is withdrawn.")
                merged = {c: item[c] for c in _EDITABLE} | changes
                has_dimension = any(
                    merged[c] is not None for c in ("width_mm", "height_mm", "depth_mm")
                )
                if has_dimension != (merged["dimension_basis"] is not None):
                    raise _invalid(
                        "dimension_basis", "dimensions and dimension_basis are given together"
                    )
                sets = ", ".join(f"{c} = :{c}" for c in changes)
                await s.execute(
                    text(
                        f"UPDATE core.component_inventory_item SET {sets}, updated_at = now() "
                        "WHERE organization_id = :org AND id = :id"
                    ),
                    {**changes, "org": ctx.org_id, "id": item_id},
                )
                await record_audit(
                    s,
                    ctx,
                    action="inventory_item.updated",
                    entity_type="component_inventory_item",
                    entity_id=item_id,
                    changes={"fields": sorted(changes), "status": item["status"]},
                    request_id=rid,
                )
                return await self._out(s, ctx, item_id)

    async def confirm(self, ctx: TenantContext, item_id: uuid.UUID, rid: str | None) -> ItemOut:
        authorize(ctx, Permission.INVENTORY_WRITE)
        with _database_rules():
            async with tenant_session(self.db, ctx) as s:
                survey_id = await self._survey_of(s, ctx, item_id)
                await self._lock_survey(s, ctx, survey_id)
                item = await self._lock_item(s, ctx, item_id)
                if item["status"] != "draft":
                    raise ItemNotDraft(f"The inventory item is {item['status']}, not a draft.")
                await s.execute(
                    text(
                        "UPDATE core.component_inventory_item SET status = 'confirmed', "
                        "confirmed_by = :user, confirmed_at = now(), updated_at = now() "
                        "WHERE organization_id = :org AND id = :id"
                    ),
                    {"org": ctx.org_id, "id": item_id, "user": ctx.user_id},
                )
                await record_audit(
                    s,
                    ctx,
                    action="inventory_item.confirmed",
                    entity_type="component_inventory_item",
                    entity_id=item_id,
                    changes={"status_from": "draft", "status_to": "confirmed"},
                    request_id=rid,
                )
                return await self._out(s, ctx, item_id)

    async def withdraw(
        self, ctx: TenantContext, item_id: uuid.UUID, body: WithdrawRequest, rid: str | None
    ) -> ItemOut:
        authorize(ctx, Permission.INVENTORY_WRITE)
        with _database_rules():
            async with tenant_session(self.db, ctx) as s:
                survey_id = await self._survey_of(s, ctx, item_id)
                await self._lock_survey(s, ctx, survey_id)
                item = await self._lock_item(s, ctx, item_id)
                if item["status"] == "withdrawn":
                    raise ItemWithdrawn("The inventory item is already withdrawn.")
                await s.execute(
                    text(
                        "UPDATE core.component_inventory_item SET status = 'withdrawn', "
                        "withdrawn_by = :user, withdrawn_at = now(), withdraw_reason = :reason, "
                        "updated_at = now() WHERE organization_id = :org AND id = :id"
                    ),
                    {"org": ctx.org_id, "id": item_id, "user": ctx.user_id, "reason": body.reason},
                )
                await record_audit(
                    s,
                    ctx,
                    action="inventory_item.withdrawn",
                    entity_type="component_inventory_item",
                    entity_id=item_id,
                    changes={"status_from": item["status"], "status_to": "withdrawn"},
                    request_id=rid,
                )
                return await self._out(s, ctx, item_id)

    # ------------------------------------------------------------- reads

    async def get(self, ctx: TenantContext, item_id: uuid.UUID) -> ItemOut:
        authorize(ctx, Permission.ORG_READ)
        async with tenant_session(self.db, ctx) as s:
            return await self._out(s, ctx, item_id)

    async def list_items(
        self,
        ctx: TenantContext,
        survey_id: uuid.UUID,
        *,
        status: str | None,
        category: str | None,
        cursor: uuid.UUID | None,
        limit: int,
    ) -> Page[ItemOut]:
        authorize(ctx, Permission.ORG_READ)
        async with tenant_session(self.db, ctx) as s:
            exists = await s.execute(
                text(
                    "SELECT 1 FROM core.pre_demolition_survey "
                    "WHERE organization_id = :org AND id = :id"
                ),
                {"org": ctx.org_id, "id": survey_id},
            )
            if exists.first() is None:
                raise NotFound("Survey not found.")
            rows = (
                (
                    await s.execute(
                        text(
                            f"SELECT {_ITEM} FROM core.component_inventory_item i "
                            "WHERE i.organization_id = :org "
                            "AND i.pre_demolition_survey_id = :survey "
                            "AND (CAST(:status AS text) IS NULL "
                            "OR i.status = CAST(:status AS text)) "
                            "AND (CAST(:category AS text) IS NULL "
                            "OR i.category = CAST(:category AS text)) "
                            "AND (CAST(:cursor AS uuid) IS NULL OR i.id < CAST(:cursor AS uuid)) "
                            "ORDER BY i.id DESC LIMIT :limit"
                        ),
                        {
                            "org": ctx.org_id,
                            "survey": survey_id,
                            "status": status,
                            "category": category,
                            "cursor": cursor,
                            "limit": limit + 1,
                        },
                    )
                )
                .mappings()
                .all()
            )
        return page(rows, limit, _item_out, lambda r: r["id"])

    # ----------------------------------------------------------- helpers

    async def _lock_survey(self, s: AsyncSession, ctx: TenantContext, survey_id: uuid.UUID) -> None:
        row = (
            await s.execute(
                text(
                    "SELECT status FROM core.pre_demolition_survey "
                    "WHERE organization_id = :org AND id = :id FOR SHARE"
                ),
                {"org": ctx.org_id, "id": survey_id},
            )
        ).first()
        if row is None:
            raise NotFound("Survey not found.")
        if row.status == "completed":
            raise SurveyCompleted("The survey is completed: its inventory is frozen.")

    async def _survey_of(
        self, s: AsyncSession, ctx: TenantContext, item_id: uuid.UUID
    ) -> uuid.UUID:
        row = (
            await s.execute(
                text(
                    "SELECT pre_demolition_survey_id FROM core.component_inventory_item "
                    "WHERE organization_id = :org AND id = :id"
                ),
                {"org": ctx.org_id, "id": item_id},
            )
        ).first()
        if row is None:
            raise NotFound("Inventory item not found.")
        survey_id: uuid.UUID = row.pre_demolition_survey_id
        return survey_id

    async def _lock_item(
        self, s: AsyncSession, ctx: TenantContext, item_id: uuid.UUID
    ) -> RowMapping:
        row = (
            (
                await s.execute(
                    text(
                        "SELECT * FROM core.component_inventory_item "
                        "WHERE organization_id = :org AND id = :id FOR UPDATE"
                    ),
                    {"org": ctx.org_id, "id": item_id},
                )
            )
            .mappings()
            .first()
        )
        if row is None:
            raise NotFound("Inventory item not found.")
        return row

    async def _out(self, s: AsyncSession, ctx: TenantContext, item_id: uuid.UUID) -> ItemOut:
        row = (
            (
                await s.execute(
                    text(
                        f"SELECT {_ITEM} FROM core.component_inventory_item i "
                        "WHERE i.organization_id = :org AND i.id = :id"
                    ),
                    {"org": ctx.org_id, "id": item_id},
                )
            )
            .mappings()
            .first()
        )
        if row is None:
            raise NotFound("Inventory item not found.")
        evidence = (
            (
                await s.execute(
                    text(
                        "SELECT * FROM core.component_evidence WHERE organization_id = :org "
                        "AND component_inventory_item_id = :id ORDER BY id"
                    ),
                    {"org": ctx.org_id, "id": item_id},
                )
            )
            .mappings()
            .all()
        )
        return _item_out(row, list(evidence))

    async def _check_media(
        self,
        s: AsyncSession,
        ctx: TenantContext,
        survey_id: uuid.UUID,
        media_id: uuid.UUID,
        field: str,
    ) -> None:
        row = (
            await s.execute(
                text(
                    "SELECT m.kind, m.status, n.pre_demolition_survey_id AS survey_id "
                    "FROM core.media_asset m JOIN core.inspection n "
                    "ON n.organization_id = m.organization_id AND n.id = m.inspection_id "
                    "WHERE m.organization_id = :org AND m.id = :id"
                ),
                {"org": ctx.org_id, "id": media_id},
            )
        ).first()
        if row is None or row.survey_id != survey_id:
            raise _invalid(field, "unknown photograph for this survey")
        if row.kind != "image" or row.status != "uploaded":
            raise _invalid(field, "evidence must be an uploaded image")

    async def _detection_evidence(
        self,
        s: AsyncSession,
        ctx: TenantContext,
        survey_id: uuid.UUID,
        prediction_id: uuid.UUID | None,
        review_id: uuid.UUID | None,
        spec: catalog.ContextSpec,
    ) -> tuple[str, dict[str, Any]]:
        """The category and evidence reference of a reviewed detection."""
        if prediction_id is not None:
            row = (
                await s.execute(
                    text(
                        "SELECT p.id, p.media_asset_id, p.type, p.label_code, p.taxonomy_id, "
                        "p.taxonomy_version, n.pre_demolition_survey_id AS survey_id, "
                        "rv.id AS review_id, rv.decision, rv.corrected_label_code "
                        "FROM core.prediction p "
                        "JOIN core.media_asset m ON m.organization_id = p.organization_id "
                        "AND m.id = p.media_asset_id "
                        "JOIN core.inspection n ON n.organization_id = m.organization_id "
                        f"AND n.id = m.inspection_id {_LATEST_REVIEW} "
                        "WHERE p.organization_id = :org AND p.id = :id"
                    ),
                    {"org": ctx.org_id, "id": prediction_id},
                )
            ).first()
            if row is None or row.survey_id != survey_id:
                raise _invalid("prediction_id", "unknown prediction for this survey")
            if row.decision not in ELIGIBLE_DECISIONS:
                state = row.decision or "unreviewed"
                raise _invalid(
                    "prediction_id",
                    f"the prediction's current review is {state}: only accepted or "
                    "corrected detections can support an inventory item",
                    DetectionNotReviewed,
                )
            label = (
                row.corrected_label_code
                if row.decision == "corrected" and row.corrected_label_code
                else row.label_code
            )
            kind, taxonomy = row.type, (row.taxonomy_id, row.taxonomy_version)
            ref = {
                "media_asset_id": row.media_asset_id,
                "prediction_id": row.id,
                "human_review_id": row.review_id,
            }
            field = "prediction_id"
        else:
            row = (
                await s.execute(
                    text(
                        "SELECT h.id, h.media_asset_id, h.decision, h.prediction_type AS type, "
                        "h.taxonomy_id, h.taxonomy_version, h.corrected_label_code AS label, "
                        "n.pre_demolition_survey_id AS survey_id FROM core.human_review h "
                        "JOIN core.media_asset m ON m.organization_id = h.organization_id "
                        "AND m.id = h.media_asset_id "
                        "JOIN core.inspection n ON n.organization_id = m.organization_id "
                        "AND n.id = m.inspection_id "
                        "WHERE h.organization_id = :org AND h.id = :id"
                    ),
                    {"org": ctx.org_id, "id": review_id},
                )
            ).first()
            if row is None or row.survey_id != survey_id:
                raise _invalid("review_id", "unknown review for this survey")
            if row.decision != "added":
                raise _invalid(
                    "review_id", "only an added review can stand alone; give the prediction instead"
                )
            label = row.label
            kind, taxonomy = row.type, (row.taxonomy_id, row.taxonomy_version)
            ref = {
                "media_asset_id": row.media_asset_id,
                "prediction_id": None,
                "human_review_id": row.id,
            }
            field = "review_id"
        if kind != "instance":
            raise _invalid(field, "only an instance (a component) can support an inventory item")
        if taxonomy != (spec.taxonomy_id, spec.taxonomy_version) or label not in spec.labels:
            raise _invalid(field, "the detection is not in the component taxonomy")
        assert isinstance(label, str)
        return label, ref

    async def _already_linked(
        self, s: AsyncSession, ctx: TenantContext, item_id: uuid.UUID, ref: dict[str, Any]
    ) -> bool:
        row = (
            await s.execute(
                text(
                    "SELECT 1 FROM core.component_evidence WHERE organization_id = :org "
                    "AND component_inventory_item_id = :item AND ("
                    " (CAST(:pred AS uuid) IS NOT NULL AND prediction_id = CAST(:pred AS uuid))"
                    " OR (CAST(:pred AS uuid) IS NULL AND CAST(:review AS uuid) IS NOT NULL"
                    "     AND human_review_id = CAST(:review AS uuid))"
                    " OR (CAST(:pred AS uuid) IS NULL AND CAST(:review AS uuid) IS NULL"
                    "     AND prediction_id IS NULL AND human_review_id IS NULL"
                    "     AND media_asset_id = :media))"
                ),
                {
                    "org": ctx.org_id,
                    "item": item_id,
                    "pred": ref["prediction_id"],
                    "review": ref["human_review_id"],
                    "media": ref["media_asset_id"],
                },
            )
        ).first()
        return row is not None

    async def _has_primary(self, s: AsyncSession, ctx: TenantContext, item_id: uuid.UUID) -> bool:
        row = (
            await s.execute(
                text(
                    "SELECT 1 FROM core.component_evidence WHERE organization_id = :org "
                    "AND component_inventory_item_id = :id AND role = 'primary'"
                ),
                {"org": ctx.org_id, "id": item_id},
            )
        ).first()
        return row is not None

    async def _insert_evidence(
        self,
        s: AsyncSession,
        ctx: TenantContext,
        item_id: uuid.UUID,
        role: str,
        *,
        media_asset_id: uuid.UUID,
        prediction_id: uuid.UUID | None,
        human_review_id: uuid.UUID | None,
    ) -> None:
        await s.execute(
            text(
                "INSERT INTO core.component_evidence (organization_id, "
                "component_inventory_item_id, media_asset_id, prediction_id, human_review_id, "
                "role, created_by) VALUES (:org, :item, :media, :pred, :review, :role, :user)"
            ),
            {
                "org": ctx.org_id,
                "item": item_id,
                "media": media_asset_id,
                "pred": prediction_id,
                "review": human_review_id,
                "role": role,
                "user": ctx.user_id,
            },
        )
