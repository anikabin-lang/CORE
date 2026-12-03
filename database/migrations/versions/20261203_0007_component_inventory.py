"""Component inventory items and evidence (Phase 1.1 Task 09, D-028).

A ``component_inventory_item`` is a physical component (or group of identical
ones) of one pre-demolition survey, confirmed by a person. ``component_evidence``
links it to photographs and, optionally, to a **reviewed** detection: a
prediction whose current review is accepted or corrected, or an added review.
Predictions and reviews are never touched.

Rules enforced by PostgreSQL (the services check them first for clean errors):

* Items and evidence are organisation-scoped (composite FKs, FORCE RLS) and can
  never be deleted. Evidence is append-only.
* Evidence media must belong to an inspection of the item's survey; a
  prediction's media, and a review's prediction and media, must agree (composite
  FKs). A prediction is evidence only through its *current* accepted or
  corrected review, and only an ``instance`` (a component, not a material).
* One detection supports at most one non-withdrawn item (advisory lock).
* Identity and provenance of an item are fixed; status moves are
  draft -> confirmed | withdrawn and confirmed -> withdrawn; withdrawn is final.
* A completed survey's inventory is frozen. Completing a survey is refused
  while a draft item exists; item writes take the survey row FOR SHARE and the
  completion takes it FOR UPDATE, so the two cannot race past each other.
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op
from sqlalchemy.util import await_only

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES = ("component_inventory_item", "component_evidence")


def _text(column: str, max_length: int, *, required: bool = False) -> str:
    if required:
        return (
            f"{column} text NOT NULL CHECK (pg_catalog.length(pg_catalog.btrim({column})) "
            f"BETWEEN 1 AND {max_length})"
        )
    return f"{column} text CHECK (pg_catalog.length({column}) <= {max_length})"


_CODE = "'^[a-z][a-z0-9_.-]{0,99}$'"

_PREDICTION_KEYS = """
ALTER TABLE core.prediction ADD CONSTRAINT prediction_org_media_id_key
  UNIQUE (organization_id, media_asset_id, id);
ALTER TABLE core.human_review ADD CONSTRAINT human_review_org_media_id_key
  UNIQUE (organization_id, media_asset_id, id);
ALTER TABLE core.human_review ADD CONSTRAINT human_review_org_prediction_id_key
  UNIQUE (organization_id, prediction_id, id);
"""

_TABLES = f"""
CREATE TABLE core.component_inventory_item (
  id              uuid PRIMARY KEY DEFAULT uuidv7(),
  organization_id uuid NOT NULL REFERENCES core.organization (id) ON DELETE RESTRICT,
  pre_demolition_survey_id uuid NOT NULL,
  category        text NOT NULL CHECK (category ~ {_CODE}),
  taxonomy_id     text NOT NULL CHECK (pg_catalog.length(taxonomy_id) BETWEEN 1 AND 100),
  taxonomy_version text NOT NULL CHECK (pg_catalog.length(taxonomy_version) BETWEEN 1 AND 50),
  {_text("subcategory", 100)},
  {_text("primary_material", 100)},
  {_text("description", 2000)},
  quantity        numeric(10,2) NOT NULL DEFAULT 1 CHECK (quantity > 0),
  unit            text NOT NULL DEFAULT 'each' CHECK (unit IN ('each', 'm', 'm2')),
  {_text("level", 100)},
  {_text("zone_or_room", 200)},
  {_text("location_note", 1000)},
  condition       text NOT NULL DEFAULT 'unknown'
                  CHECK (condition IN ('good', 'fair', 'poor', 'damaged', 'unknown')),
  reuse_potential text NOT NULL DEFAULT 'undetermined'
                  CHECK (reuse_potential IN ('reusable', 'reusable_after_repair',
                                             'recyclable_only', 'not_recoverable',
                                             'undetermined')),
  width_mm        numeric(9,1) CHECK (width_mm > 0 AND width_mm <= 100000),
  height_mm       numeric(9,1) CHECK (height_mm > 0 AND height_mm <= 100000),
  depth_mm        numeric(9,1) CHECK (depth_mm > 0 AND depth_mm <= 100000),
  dimension_basis text CHECK (dimension_basis IN ('measured', 'estimated', 'from_drawing',
                                                  'ai_estimated')),
  category_basis  text NOT NULL CHECK (category_basis IN ('ai_reviewed', 'manual')),
  status          text NOT NULL DEFAULT 'draft'
                  CHECK (status IN ('draft', 'confirmed', 'withdrawn')),
  created_by      uuid NOT NULL REFERENCES core."user" (id) ON DELETE RESTRICT,
  confirmed_by    uuid REFERENCES core."user" (id) ON DELETE RESTRICT,
  confirmed_at    timestamptz,
  withdrawn_by    uuid REFERENCES core."user" (id) ON DELETE RESTRICT,
  withdrawn_at    timestamptz,
  {_text("withdraw_reason", 1000)},
  created_at      timestamptz NOT NULL DEFAULT now(),
  updated_at      timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT component_inventory_item_org_id_key UNIQUE (organization_id, id),
  CONSTRAINT component_inventory_item_survey_fkey
    FOREIGN KEY (organization_id, pre_demolition_survey_id)
    REFERENCES core.pre_demolition_survey (organization_id, id) ON DELETE RESTRICT,
  CONSTRAINT component_inventory_item_dimension_basis CHECK (
    (dimension_basis IS NULL) = (width_mm IS NULL AND height_mm IS NULL AND depth_mm IS NULL)),
  CONSTRAINT component_inventory_item_confirmed CHECK (
    (confirmed_at IS NULL) = (confirmed_by IS NULL)
    AND (status <> 'confirmed' OR confirmed_at IS NOT NULL)
    AND (status <> 'draft' OR confirmed_at IS NULL)),
  CONSTRAINT component_inventory_item_withdrawn CHECK (
    (status = 'withdrawn') = (withdrawn_at IS NOT NULL AND withdrawn_by IS NOT NULL
                              AND withdraw_reason IS NOT NULL))
);
CREATE INDEX component_inventory_item_survey_idx
  ON core.component_inventory_item (organization_id, pre_demolition_survey_id, status);

CREATE TABLE core.component_evidence (
  id              uuid PRIMARY KEY DEFAULT uuidv7(),
  organization_id uuid NOT NULL REFERENCES core.organization (id) ON DELETE RESTRICT,
  component_inventory_item_id uuid NOT NULL,
  media_asset_id  uuid NOT NULL,
  prediction_id   uuid,
  human_review_id uuid,
  role            text NOT NULL CHECK (role IN ('primary', 'supporting')),
  created_by      uuid NOT NULL REFERENCES core."user" (id) ON DELETE RESTRICT,
  created_at      timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT component_evidence_org_id_key UNIQUE (organization_id, id),
  CONSTRAINT component_evidence_item_fkey
    FOREIGN KEY (organization_id, component_inventory_item_id)
    REFERENCES core.component_inventory_item (organization_id, id) ON DELETE RESTRICT,
  CONSTRAINT component_evidence_media_fkey FOREIGN KEY (organization_id, media_asset_id)
    REFERENCES core.media_asset (organization_id, id) ON DELETE RESTRICT,
  -- The prediction is of this media; the review is of this prediction and media.
  CONSTRAINT component_evidence_prediction_fkey
    FOREIGN KEY (organization_id, media_asset_id, prediction_id)
    REFERENCES core.prediction (organization_id, media_asset_id, id) ON DELETE RESTRICT,
  CONSTRAINT component_evidence_review_media_fkey
    FOREIGN KEY (organization_id, media_asset_id, human_review_id)
    REFERENCES core.human_review (organization_id, media_asset_id, id) ON DELETE RESTRICT,
  CONSTRAINT component_evidence_review_prediction_fkey
    FOREIGN KEY (organization_id, prediction_id, human_review_id)
    REFERENCES core.human_review (organization_id, prediction_id, id) ON DELETE RESTRICT,
  CONSTRAINT component_evidence_prediction_needs_review
    CHECK (prediction_id IS NULL OR human_review_id IS NOT NULL)
);
-- No duplicate or contradictory relationships within one item.
CREATE UNIQUE INDEX component_evidence_photo_key
  ON core.component_evidence (organization_id, component_inventory_item_id, media_asset_id)
  WHERE prediction_id IS NULL AND human_review_id IS NULL;
CREATE UNIQUE INDEX component_evidence_prediction_key
  ON core.component_evidence (organization_id, component_inventory_item_id, prediction_id)
  WHERE prediction_id IS NOT NULL;
CREATE UNIQUE INDEX component_evidence_review_key
  ON core.component_evidence (organization_id, component_inventory_item_id, human_review_id)
  WHERE human_review_id IS NOT NULL;
CREATE UNIQUE INDEX component_evidence_primary_key
  ON core.component_evidence (organization_id, component_inventory_item_id)
  WHERE role = 'primary';
CREATE INDEX component_evidence_media_idx ON core.component_evidence (organization_id, media_asset_id);
"""

_FUNCTIONS = """
-- Item rules. FOR SHARE on the survey serialises with its completion (FOR UPDATE).
CREATE FUNCTION core.component_inventory_item_guard() RETURNS trigger
  LANGUAGE plpgsql
  SET search_path = pg_catalog, pg_temp
AS $fn$
DECLARE
  survey_status text;
BEGIN
  SELECT v.status INTO survey_status
    FROM core.pre_demolition_survey v
   WHERE v.organization_id = NEW.organization_id AND v.id = NEW.pre_demolition_survey_id
     FOR SHARE;
  IF NOT FOUND THEN
    RETURN NEW;  -- reported by the foreign key
  END IF;
  IF survey_status = 'completed' THEN
    RAISE EXCEPTION 'survey % is completed: its inventory is frozen', NEW.pre_demolition_survey_id
      USING ERRCODE = 'object_not_in_prerequisite_state';
  END IF;
  IF TG_OP = 'INSERT' THEN
    IF NEW.status <> 'draft' THEN
      RAISE EXCEPTION 'a new inventory item must be a draft' USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
  END IF;
  IF (NEW.id, NEW.organization_id, NEW.pre_demolition_survey_id, NEW.category, NEW.taxonomy_id,
      NEW.taxonomy_version, NEW.category_basis, NEW.created_by, NEW.created_at)
     IS DISTINCT FROM
     (OLD.id, OLD.organization_id, OLD.pre_demolition_survey_id, OLD.category, OLD.taxonomy_id,
      OLD.taxonomy_version, OLD.category_basis, OLD.created_by, OLD.created_at) THEN
    RAISE EXCEPTION 'the identity and category provenance of an inventory item are fixed'
      USING ERRCODE = 'check_violation';
  END IF;
  IF OLD.status = 'withdrawn' THEN
    RAISE EXCEPTION 'inventory item % is withdrawn and cannot change', OLD.id
      USING ERRCODE = 'object_not_in_prerequisite_state';
  END IF;
  IF NEW.status <> OLD.status AND NOT (
       (OLD.status = 'draft' AND NEW.status IN ('confirmed', 'withdrawn'))
       OR (OLD.status = 'confirmed' AND NEW.status = 'withdrawn')) THEN
    RAISE EXCEPTION 'inventory item % cannot move from % to %', OLD.id, OLD.status, NEW.status
      USING ERRCODE = 'object_not_in_prerequisite_state';
  END IF;
  IF OLD.confirmed_at IS NOT NULL
     AND (NEW.confirmed_at, NEW.confirmed_by) IS DISTINCT FROM (OLD.confirmed_at, OLD.confirmed_by) THEN
    RAISE EXCEPTION 'confirmation cannot be changed' USING ERRCODE = 'check_violation';
  END IF;
  RETURN NEW;
END
$fn$;

-- A survey cannot complete while an item is still a draft.
CREATE FUNCTION core.survey_completion_requires_no_draft_inventory() RETURNS trigger
  LANGUAGE plpgsql
  SET search_path = pg_catalog, pg_temp
AS $fn$
BEGIN
  IF NEW.status = 'completed' AND OLD.status <> 'completed' AND EXISTS (
       SELECT 1 FROM core.component_inventory_item i
        WHERE i.organization_id = NEW.organization_id
          AND i.pre_demolition_survey_id = NEW.id AND i.status = 'draft') THEN
    RAISE EXCEPTION 'survey % still has draft inventory items', NEW.id
      USING ERRCODE = 'object_not_in_prerequisite_state';
  END IF;
  RETURN NEW;
END
$fn$;

-- Evidence rules (see the module docstring).
CREATE FUNCTION core.component_evidence_guard() RETURNS trigger
  LANGUAGE plpgsql
  SET search_path = pg_catalog, pg_temp
AS $fn$
DECLARE
  item_status text;
  item_survey uuid;
  survey_status text;
  media_survey uuid;
  media_state text;
  media_kind text;
  latest_id uuid;
  latest_decision text;
  detection_type text;
BEGIN
  SELECT i.status, i.pre_demolition_survey_id INTO item_status, item_survey
    FROM core.component_inventory_item i
   WHERE i.organization_id = NEW.organization_id AND i.id = NEW.component_inventory_item_id
     FOR SHARE;
  IF NOT FOUND THEN
    RETURN NEW;  -- reported by the foreign key
  END IF;
  SELECT v.status INTO survey_status FROM core.pre_demolition_survey v
   WHERE v.organization_id = NEW.organization_id AND v.id = item_survey FOR SHARE;
  IF item_status = 'withdrawn' OR survey_status = 'completed' THEN
    RAISE EXCEPTION 'evidence cannot be added to this inventory item'
      USING ERRCODE = 'object_not_in_prerequisite_state';
  END IF;

  SELECT n.pre_demolition_survey_id, m.status, m.kind INTO media_survey, media_state, media_kind
    FROM core.media_asset m
    JOIN core.inspection n ON n.organization_id = m.organization_id AND n.id = m.inspection_id
   WHERE m.organization_id = NEW.organization_id AND m.id = NEW.media_asset_id;
  IF media_survey IS DISTINCT FROM item_survey THEN
    RAISE EXCEPTION 'the media does not belong to an inspection of the item''s survey'
      USING ERRCODE = 'check_violation';
  END IF;
  IF media_state <> 'uploaded' OR media_kind <> 'image' THEN
    RAISE EXCEPTION 'evidence must be an uploaded image' USING ERRCODE = 'check_violation';
  END IF;

  IF NEW.prediction_id IS NOT NULL THEN
    SELECT h.id, h.decision INTO latest_id, latest_decision
      FROM core.human_review h
     WHERE h.organization_id = NEW.organization_id AND h.prediction_id = NEW.prediction_id
     ORDER BY h.created_at DESC, h.id DESC LIMIT 1;
    IF latest_id IS DISTINCT FROM NEW.human_review_id
       OR latest_decision NOT IN ('accepted', 'corrected') THEN
      RAISE EXCEPTION 'prediction % has no current accepted or corrected review', NEW.prediction_id
        USING ERRCODE = 'check_violation';
    END IF;
    SELECT p.type INTO detection_type FROM core.prediction p
     WHERE p.organization_id = NEW.organization_id AND p.id = NEW.prediction_id;
  ELSIF NEW.human_review_id IS NOT NULL THEN
    SELECT h.prediction_type INTO detection_type FROM core.human_review h
     WHERE h.organization_id = NEW.organization_id AND h.id = NEW.human_review_id
       AND h.decision = 'added';
    IF NOT FOUND THEN
      RAISE EXCEPTION 'only an added review can stand alone as evidence'
        USING ERRCODE = 'check_violation';
    END IF;
  END IF;
  IF detection_type IS NOT NULL AND detection_type <> 'instance' THEN
    RAISE EXCEPTION 'only an instance (a component) can support an inventory item'
      USING ERRCODE = 'check_violation';
  END IF;

  -- One physical item per detection (a withdrawn item releases it).
  IF NEW.prediction_id IS NOT NULL OR NEW.human_review_id IS NOT NULL THEN
    PERFORM pg_advisory_xact_lock(
      pg_catalog.hashtextextended(coalesce(NEW.prediction_id, NEW.human_review_id)::text, 0));
    IF EXISTS (
         SELECT 1 FROM core.component_evidence e
           JOIN core.component_inventory_item i
             ON i.organization_id = e.organization_id AND i.id = e.component_inventory_item_id
          WHERE e.organization_id = NEW.organization_id
            AND e.component_inventory_item_id <> NEW.component_inventory_item_id
            AND i.status <> 'withdrawn'
            AND (e.prediction_id = NEW.prediction_id
                 OR (NEW.prediction_id IS NULL AND e.human_review_id = NEW.human_review_id))) THEN
      RAISE EXCEPTION 'this detection already supports another inventory item'
        USING ERRCODE = 'unique_violation';
    END IF;
  END IF;
  RETURN NEW;
END
$fn$;

REVOKE ALL ON FUNCTION core.component_inventory_item_guard() FROM PUBLIC;
REVOKE ALL ON FUNCTION core.survey_completion_requires_no_draft_inventory() FROM PUBLIC;
REVOKE ALL ON FUNCTION core.component_evidence_guard() FROM PUBLIC;

CREATE TRIGGER component_inventory_item_guard BEFORE INSERT OR UPDATE
  ON core.component_inventory_item
  FOR EACH ROW EXECUTE FUNCTION core.component_inventory_item_guard();
CREATE TRIGGER pre_demolition_survey_completion_guard BEFORE UPDATE OF status
  ON core.pre_demolition_survey
  FOR EACH ROW EXECUTE FUNCTION core.survey_completion_requires_no_draft_inventory();
CREATE TRIGGER component_evidence_guard BEFORE INSERT ON core.component_evidence
  FOR EACH ROW EXECUTE FUNCTION core.component_evidence_guard();

""" + "\n".join(
    f"CREATE TRIGGER {t}_no_delete BEFORE DELETE ON core.{t}\n"
    "  FOR EACH ROW EXECUTE FUNCTION core.reject_append_only_change();\n"
    f"CREATE TRIGGER {t}_no_truncate BEFORE TRUNCATE ON core.{t}\n"
    "  FOR EACH STATEMENT EXECUTE FUNCTION core.reject_append_only_change();"
    for t in TABLES
) + """
CREATE TRIGGER component_evidence_no_update BEFORE UPDATE ON core.component_evidence
  FOR EACH ROW EXECUTE FUNCTION core.reject_append_only_change();
"""

_TENANT = "organization_id = core.current_org_id()"
_RLS = "\n".join(
    f"ALTER TABLE core.{t} ENABLE ROW LEVEL SECURITY;\n"
    f"ALTER TABLE core.{t} FORCE ROW LEVEL SECURITY;\n"
    f"CREATE POLICY tenant_isolation ON core.{t} TO core_app\n"
    f"  USING ({_TENANT}) WITH CHECK ({_TENANT});"
    for t in TABLES
)

_GRANTS = """
GRANT SELECT, INSERT ON core.component_inventory_item, core.component_evidence TO core_app;
GRANT UPDATE (subcategory, primary_material, description, quantity, unit, level, zone_or_room,
              location_note, condition, reuse_potential, width_mm, height_mm, depth_mm,
              dimension_basis, status, confirmed_by, confirmed_at, withdrawn_by, withdrawn_at,
              withdraw_reason, updated_at)
  ON core.component_inventory_item TO core_app;
"""

_DOWNGRADE = """
DROP TABLE core.component_evidence;
DROP TABLE core.component_inventory_item;
DROP TRIGGER pre_demolition_survey_completion_guard ON core.pre_demolition_survey;
DROP FUNCTION core.component_evidence_guard();
DROP FUNCTION core.survey_completion_requires_no_draft_inventory();
DROP FUNCTION core.component_inventory_item_guard();
ALTER TABLE core.human_review DROP CONSTRAINT human_review_org_prediction_id_key;
ALTER TABLE core.human_review DROP CONSTRAINT human_review_org_media_id_key;
ALTER TABLE core.prediction DROP CONSTRAINT prediction_org_media_id_key;
"""


def _execute_script(sql: str) -> None:
    connection = op.get_bind().connection
    await_only(connection.driver_connection.execute(sql))


def upgrade() -> None:
    for block in (_PREDICTION_KEYS, _TABLES, _FUNCTIONS, _RLS, _GRANTS):
        _execute_script(block)


def downgrade() -> None:
    _execute_script(_DOWNGRADE)
