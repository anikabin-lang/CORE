"""Core operational domain: sites, projects, buildings, surveys, loads, weighing,
inspections and media metadata.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-03

Phase 1.1 Task 05 (DATABASE.md §4.2–4.4, D-015, D-018, D-024).

Every table is tenant-owned: ``organization_id``, ``UNIQUE (organization_id, id)``,
composite foreign keys for every tenant reference (foreign-key checks ignore
RLS, so these, not RLS, make cross-tenant references impossible), and RLS
enabled and forced with the same ``tenant_isolation`` policy as revision 0001.

Integrity rules held by the database, not just the service:

* ``incoming_load.origin_project_id`` is set if and only if
  ``origin_kind = 'own_project'``, and can only point at the same
  organisation's project. There is no column that could reference another
  organisation's rows (D-018).
* ``weighbridge_record`` is append-only (trigger plus SELECT/INSERT grants
  only). Either gross and tare are both recorded and ``net = gross - tare``, or
  only net is (a net-only ticket). A correction supersedes exactly one earlier
  record **of the same load**, and each record is superseded at most once.
* ``inspection`` has exactly one subject, matching ``context``; ``core_app``
  cannot update the subject or context columns after insert.
* ``media_asset`` has exactly one owner: an inspection, or (documents only) a
  load. A trigger refuses new media on an inspection that is not ``open``,
  locking the inspection row so completion cannot race with it.
* Columns ``core_app`` may update are granted per column; ownership columns
  (``organization_id``, parents) are never updatable.

The downgrade removes everything this revision created.
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op
from sqlalchemy.util import await_only

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _text(column: str, max_length: int, *, required: bool = False) -> str:
    """A free-text column with a length limit (and non-blank when required)."""
    if required:
        return (
            f"{column} text NOT NULL CHECK (pg_catalog.length(pg_catalog.btrim({column})) "
            f"BETWEEN 1 AND {max_length})"
        )
    return f"{column} text CHECK (pg_catalog.length({column}) <= {max_length})"


_TIMESTAMPS = """
  created_at      timestamptz NOT NULL DEFAULT now(),
  updated_at      timestamptz NOT NULL DEFAULT now()"""

_FUNCTIONS = """
-- New media may only be attached to an open inspection. Runs as the inserting
-- role (core_app, under RLS); FOR SHARE blocks a concurrent status change
-- until this transaction ends.
CREATE FUNCTION core.media_asset_requires_open_inspection() RETURNS trigger
  LANGUAGE plpgsql
  SET search_path = pg_catalog, pg_temp
AS $fn$
DECLARE
  inspection_status text;
BEGIN
  IF NEW.inspection_id IS NULL THEN
    RETURN NEW;
  END IF;
  SELECT i.status INTO inspection_status
    FROM core.inspection i
   WHERE i.organization_id = NEW.organization_id AND i.id = NEW.inspection_id
     FOR SHARE;
  IF FOUND AND inspection_status <> 'open' THEN
    RAISE EXCEPTION 'inspection % is %, not open', NEW.inspection_id, inspection_status
      USING ERRCODE = 'object_not_in_prerequisite_state';
  END IF;
  RETURN NEW;  -- a missing inspection is reported by the foreign key
END
$fn$;
REVOKE ALL ON FUNCTION core.media_asset_requires_open_inspection() FROM PUBLIC;
"""

_TABLES = f"""
CREATE TABLE core.site (
  id              uuid PRIMARY KEY DEFAULT uuidv7(),
  organization_id uuid NOT NULL REFERENCES core.organization (id) ON DELETE RESTRICT,
  {_text("name", 200, required=True)},
  kind            text NOT NULL CHECK (kind IN ('demolition_site', 'recovery_facility', 'other')),
  {_text("address", 1000)},
  latitude        numeric(9,6) CHECK (latitude BETWEEN -90 AND 90),
  longitude       numeric(9,6) CHECK (longitude BETWEEN -180 AND 180),
  created_by      uuid REFERENCES core."user" (id) ON DELETE RESTRICT,{_TIMESTAMPS},
  archived_at     timestamptz,
  CONSTRAINT site_org_id_key UNIQUE (organization_id, id),
  CONSTRAINT site_coordinates_pair CHECK ((latitude IS NULL) = (longitude IS NULL))
);

CREATE TABLE core.project (
  id              uuid PRIMARY KEY DEFAULT uuidv7(),
  organization_id uuid NOT NULL REFERENCES core.organization (id) ON DELETE RESTRICT,
  site_id         uuid NOT NULL,
  {_text("name", 200, required=True)},
  {_text("reference", 100)},
  status          text NOT NULL DEFAULT 'planned'
                  CHECK (status IN ('planned', 'active', 'completed', 'archived')),
  start_date      date,
  end_date        date,
  {_text("description", 4000)},
  created_by      uuid REFERENCES core."user" (id) ON DELETE RESTRICT,{_TIMESTAMPS},
  CONSTRAINT project_org_id_key UNIQUE (organization_id, id),
  CONSTRAINT project_site_fkey FOREIGN KEY (organization_id, site_id)
    REFERENCES core.site (organization_id, id) ON DELETE RESTRICT,
  CONSTRAINT project_dates_ordered CHECK (end_date >= start_date)
);
CREATE INDEX project_site_idx ON core.project (organization_id, site_id);

CREATE TABLE core.building (
  id              uuid PRIMARY KEY DEFAULT uuidv7(),
  organization_id uuid NOT NULL REFERENCES core.organization (id) ON DELETE RESTRICT,
  project_id      uuid NOT NULL,
  {_text("name", 200, required=True)},
  {_text("address_or_reference", 1000)},
  use_type        text CHECK (use_type IN ('residential', 'commercial', 'industrial',
                                           'institutional', 'mixed', 'other')),
  storeys         smallint CHECK (storeys BETWEEN 0 AND 300),
  year_built      smallint CHECK (year_built BETWEEN 1000 AND 2100),
  gross_floor_area_m2 numeric(12,2) CHECK (gross_floor_area_m2 > 0),
  {_text("notes", 4000)},
  created_by      uuid REFERENCES core."user" (id) ON DELETE RESTRICT,{_TIMESTAMPS},
  archived_at     timestamptz,
  CONSTRAINT building_org_id_key UNIQUE (organization_id, id),
  CONSTRAINT building_project_fkey FOREIGN KEY (organization_id, project_id)
    REFERENCES core.project (organization_id, id) ON DELETE RESTRICT
);
CREATE INDEX building_project_idx ON core.building (organization_id, project_id);

CREATE TABLE core.pre_demolition_survey (
  id              uuid PRIMARY KEY DEFAULT uuidv7(),
  organization_id uuid NOT NULL REFERENCES core.organization (id) ON DELETE RESTRICT,
  building_id     uuid NOT NULL,
  status          text NOT NULL DEFAULT 'draft'
                  CHECK (status IN ('draft', 'in_progress', 'completed')),
  surveyor_user_id uuid,
  {_text("surveyor_name", 200)},
  started_on      date,
  completed_on    date,
  {_text("summary", 4000)},
  created_by      uuid REFERENCES core."user" (id) ON DELETE RESTRICT,{_TIMESTAMPS},
  CONSTRAINT pre_demolition_survey_org_id_key UNIQUE (organization_id, id),
  CONSTRAINT pre_demolition_survey_building_fkey FOREIGN KEY (organization_id, building_id)
    REFERENCES core.building (organization_id, id) ON DELETE RESTRICT,
  -- The surveyor, when a user, is a member of the same organisation.
  CONSTRAINT pre_demolition_survey_surveyor_fkey FOREIGN KEY (organization_id, surveyor_user_id)
    REFERENCES core.membership (organization_id, user_id) ON DELETE RESTRICT,
  CONSTRAINT pre_demolition_survey_dates_ordered CHECK (completed_on >= started_on),
  CONSTRAINT pre_demolition_survey_completed_on CHECK
    ((status = 'completed') = (completed_on IS NOT NULL))
);
CREATE INDEX pre_demolition_survey_building_idx
  ON core.pre_demolition_survey (organization_id, building_id);

CREATE TABLE core.incoming_load (
  id              uuid PRIMARY KEY DEFAULT uuidv7(),
  organization_id uuid NOT NULL REFERENCES core.organization (id) ON DELETE RESTRICT,
  site_id         uuid NOT NULL,  -- the receiving facility
  {_text("reference", 100, required=True)},
  received_at     timestamptz NOT NULL DEFAULT now(),
  status          text NOT NULL DEFAULT 'received'
                  CHECK (status IN ('received', 'inspecting', 'reviewed', 'accepted', 'rejected')),
  {_text("notes", 4000)},
  -- Origin (D-018). Value basis: declared.
  origin_kind     text NOT NULL DEFAULT 'unknown'
                  CHECK (origin_kind IN ('own_project', 'external', 'unknown')),
  origin_project_id uuid,
  {_text("origin_org_name", 300)},
  {_text("origin_site_address", 1000)},
  {_text("origin_contact", 300)},
  {_text("origin_external_ref", 200)},
  {_text("generator_registration_no", 100)},
  {_text("transport_document_no", 100)},
  {_text("vehicle_registration", 50)},
  {_text("haulier", 300)},
  {_text("declared_material", 300)},
  declared_source_activity text NOT NULL DEFAULT 'unknown'
                  CHECK (declared_source_activity IN
                         ('demolition', 'construction', 'renovation', 'unknown')),
  {_text("origin_declared_by", 300)},
  origin_recorded_by uuid REFERENCES core."user" (id) ON DELETE RESTRICT,
  origin_recorded_at timestamptz,
  created_by      uuid REFERENCES core."user" (id) ON DELETE RESTRICT,{_TIMESTAMPS},
  archived_at     timestamptz,
  CONSTRAINT incoming_load_org_id_key UNIQUE (organization_id, id),
  CONSTRAINT incoming_load_reference_key UNIQUE (organization_id, reference),
  CONSTRAINT incoming_load_site_fkey FOREIGN KEY (organization_id, site_id)
    REFERENCES core.site (organization_id, id) ON DELETE RESTRICT,
  -- Same organisation only: the composite key cannot reach another tenant.
  CONSTRAINT incoming_load_origin_project_fkey FOREIGN KEY (organization_id, origin_project_id)
    REFERENCES core.project (organization_id, id) ON DELETE RESTRICT,
  CONSTRAINT incoming_load_origin_project_iff_own CHECK
    ((origin_kind = 'own_project') = (origin_project_id IS NOT NULL))
);
CREATE INDEX incoming_load_site_received_idx
  ON core.incoming_load (organization_id, site_id, received_at DESC);
CREATE INDEX incoming_load_origin_project_idx
  ON core.incoming_load (organization_id, origin_project_id)
  WHERE origin_project_id IS NOT NULL;

CREATE TABLE core.weighbridge_record (
  id              uuid PRIMARY KEY DEFAULT uuidv7(),
  organization_id uuid NOT NULL REFERENCES core.organization (id) ON DELETE RESTRICT,
  incoming_load_id uuid NOT NULL,
  -- Canonical unit: kilograms. entered_unit is the unit on the ticket.
  gross_kg        numeric(12,3) CHECK (gross_kg > 0),
  tare_kg         numeric(12,3) CHECK (tare_kg >= 0),
  net_kg          numeric(12,3) NOT NULL CHECK (net_kg > 0),
  entered_unit    text NOT NULL CHECK (entered_unit IN ('kg', 't')),
  {_text("ticket_reference", 100)},
  measured_at     timestamptz NOT NULL,
  source          text NOT NULL DEFAULT 'manual'
                  CHECK (source IN ('manual', 'import', 'integration')),
  supersedes_id   uuid,
  {_text("correction_reason", 1000)},
  recorded_by     uuid REFERENCES core."user" (id) ON DELETE RESTRICT,
  created_at      timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT weighbridge_record_org_id_key UNIQUE (organization_id, id),
  CONSTRAINT weighbridge_record_load_id_key UNIQUE (organization_id, incoming_load_id, id),
  CONSTRAINT weighbridge_record_load_fkey FOREIGN KEY (organization_id, incoming_load_id)
    REFERENCES core.incoming_load (organization_id, id) ON DELETE RESTRICT,
  -- A correction supersedes a record of the same load.
  CONSTRAINT weighbridge_record_supersedes_fkey
    FOREIGN KEY (organization_id, incoming_load_id, supersedes_id)
    REFERENCES core.weighbridge_record (organization_id, incoming_load_id, id)
    ON DELETE RESTRICT,
  CONSTRAINT weighbridge_record_not_self CHECK (supersedes_id <> id),
  -- Gross and tare together (net = gross - tare), or a net-only ticket.
  CONSTRAINT weighbridge_record_weights CHECK (
    (gross_kg IS NULL AND tare_kg IS NULL)
    OR (gross_kg IS NOT NULL AND tare_kg IS NOT NULL AND net_kg = gross_kg - tare_kg)
  ),
  CONSTRAINT weighbridge_record_correction_reason CHECK
    ((supersedes_id IS NULL) = (correction_reason IS NULL))
);
-- Each record is superseded at most once (corrections form a chain).
CREATE UNIQUE INDEX weighbridge_record_superseded_once_key
  ON core.weighbridge_record (organization_id, supersedes_id)
  WHERE supersedes_id IS NOT NULL;
CREATE INDEX weighbridge_record_load_idx
  ON core.weighbridge_record (organization_id, incoming_load_id, measured_at);
CREATE TRIGGER weighbridge_record_append_only
  BEFORE UPDATE OR DELETE ON core.weighbridge_record
  FOR EACH ROW EXECUTE FUNCTION core.reject_append_only_change();
CREATE TRIGGER weighbridge_record_no_truncate
  BEFORE TRUNCATE ON core.weighbridge_record
  FOR EACH STATEMENT EXECUTE FUNCTION core.reject_append_only_change();

CREATE TABLE core.inspection (
  id              uuid PRIMARY KEY DEFAULT uuidv7(),
  organization_id uuid NOT NULL REFERENCES core.organization (id) ON DELETE RESTRICT,
  context         text NOT NULL CHECK (context IN ('pre_demolition', 'incoming_load')),
  pre_demolition_survey_id uuid,
  incoming_load_id uuid,
  {_text("level", 100)},
  {_text("zone_or_room", 200)},
  {_text("location_note", 1000)},
  status          text NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'completed', 'void')),
  completed_at    timestamptz,
  voided_at       timestamptz,
  {_text("void_reason", 1000)},
  created_by      uuid REFERENCES core."user" (id) ON DELETE RESTRICT,{_TIMESTAMPS},
  CONSTRAINT inspection_org_id_key UNIQUE (organization_id, id),
  CONSTRAINT inspection_survey_fkey FOREIGN KEY (organization_id, pre_demolition_survey_id)
    REFERENCES core.pre_demolition_survey (organization_id, id) ON DELETE RESTRICT,
  CONSTRAINT inspection_load_fkey FOREIGN KEY (organization_id, incoming_load_id)
    REFERENCES core.incoming_load (organization_id, id) ON DELETE RESTRICT,
  -- Exactly one subject, and it matches the context (D-015).
  CONSTRAINT inspection_subject_matches_context CHECK (
    (context = 'pre_demolition' AND pre_demolition_survey_id IS NOT NULL
       AND incoming_load_id IS NULL)
    OR (context = 'incoming_load' AND incoming_load_id IS NOT NULL
       AND pre_demolition_survey_id IS NULL)
  ),
  CONSTRAINT inspection_completed_at CHECK ((status = 'completed') = (completed_at IS NOT NULL)),
  CONSTRAINT inspection_voided CHECK
    ((status = 'void') = (voided_at IS NOT NULL AND void_reason IS NOT NULL))
);
CREATE INDEX inspection_survey_idx ON core.inspection (organization_id, pre_demolition_survey_id)
  WHERE pre_demolition_survey_id IS NOT NULL;
CREATE INDEX inspection_load_idx ON core.inspection (organization_id, incoming_load_id)
  WHERE incoming_load_id IS NOT NULL;

CREATE TABLE core.media_asset (
  id              uuid PRIMARY KEY DEFAULT uuidv7(),
  organization_id uuid NOT NULL REFERENCES core.organization (id) ON DELETE RESTRICT,
  -- Exactly one owner (typed keys, no polymorphic subject_type/subject_id).
  inspection_id   uuid,
  incoming_load_id uuid,
  kind            text NOT NULL CHECK (kind IN ('image', 'video', 'document')),
  -- orgs/{{org_id}}/media/{{id}}/original.{{ext}} (FILE_STORAGE_AND_MEDIA.md §2)
  storage_key     text NOT NULL CHECK (pg_catalog.length(storage_key) <= 300),
  {_text("original_filename", 255)},
  content_type    text NOT NULL CHECK (content_type ~ '^[a-z]+/[a-z0-9.+-]+$'),
  byte_size       bigint NOT NULL CHECK (byte_size > 0),
  sha256          bytea CHECK (pg_catalog.octet_length(sha256) = 32),
  width           integer CHECK (width > 0),
  height          integer CHECK (height > 0),
  duration_ms     integer CHECK (duration_ms >= 0),
  captured_at     timestamptz,
  gps_lat         numeric(9,6) CHECK (gps_lat BETWEEN -90 AND 90),
  gps_lon         numeric(9,6) CHECK (gps_lon BETWEEN -180 AND 180),
  status          text NOT NULL DEFAULT 'pending'
                  CHECK (status IN ('pending', 'uploaded', 'rejected', 'deleted')),
  rendition_key   text CHECK (pg_catalog.length(rendition_key) <= 300),
  rendition_sha256 bytea CHECK (pg_catalog.octet_length(rendition_sha256) = 32),
  rendition_width integer CHECK (rendition_width > 0),
  rendition_height integer CHECK (rendition_height > 0),
  thumbnail_key   text CHECK (pg_catalog.length(thumbnail_key) <= 300),
  uploaded_by     uuid REFERENCES core."user" (id) ON DELETE RESTRICT,{_TIMESTAMPS},
  CONSTRAINT media_asset_org_id_key UNIQUE (organization_id, id),
  CONSTRAINT media_asset_storage_key_key UNIQUE (storage_key),
  CONSTRAINT media_asset_inspection_fkey FOREIGN KEY (organization_id, inspection_id)
    REFERENCES core.inspection (organization_id, id) ON DELETE RESTRICT,
  CONSTRAINT media_asset_load_fkey FOREIGN KEY (organization_id, incoming_load_id)
    REFERENCES core.incoming_load (organization_id, id) ON DELETE RESTRICT,
  CONSTRAINT media_asset_single_owner CHECK (num_nonnulls(inspection_id, incoming_load_id) = 1),
  -- Loose load documents (challans, delivery notes) only; photos belong to an inspection.
  CONSTRAINT media_asset_load_documents_only CHECK (incoming_load_id IS NULL OR kind = 'document'),
  CONSTRAINT media_asset_storage_key_scoped CHECK (pg_catalog.starts_with(
    storage_key, 'orgs/' || organization_id::text || '/media/' || id::text || '/original.')),
  CONSTRAINT media_asset_gps_pair CHECK ((gps_lat IS NULL) = (gps_lon IS NULL)),
  CONSTRAINT media_asset_uploaded_has_hash CHECK (status <> 'uploaded' OR sha256 IS NOT NULL)
);
CREATE INDEX media_asset_inspection_idx ON core.media_asset (organization_id, inspection_id)
  WHERE inspection_id IS NOT NULL;
CREATE INDEX media_asset_load_idx ON core.media_asset (organization_id, incoming_load_id)
  WHERE incoming_load_id IS NOT NULL;
CREATE TRIGGER media_asset_requires_open_inspection
  BEFORE INSERT ON core.media_asset
  FOR EACH ROW EXECUTE FUNCTION core.media_asset_requires_open_inspection();
"""

DOMAIN_TABLES = (
    "site",
    "project",
    "building",
    "pre_demolition_survey",
    "incoming_load",
    "weighbridge_record",
    "inspection",
    "media_asset",
)

_TENANT = "organization_id = core.current_org_id()"

_RLS = "\n".join(
    f"ALTER TABLE core.{t} ENABLE ROW LEVEL SECURITY;\n"
    f"ALTER TABLE core.{t} FORCE ROW LEVEL SECURITY;\n"
    f"CREATE POLICY tenant_isolation ON core.{t} TO core_app\n"
    f"  USING ({_TENANT}) WITH CHECK ({_TENANT});"
    for t in DOMAIN_TABLES
)

# core_app: SELECT and INSERT everywhere; UPDATE only on the listed columns;
# never DELETE (records are archived or change status) and nothing on
# weighbridge_record beyond SELECT/INSERT (append-only).
_GRANTS = """
GRANT SELECT, INSERT ON core.site, core.project, core.building, core.pre_demolition_survey,
  core.incoming_load, core.weighbridge_record, core.inspection, core.media_asset TO core_app;

GRANT UPDATE (name, kind, address, latitude, longitude, updated_at, archived_at)
  ON core.site TO core_app;
GRANT UPDATE (name, reference, status, start_date, end_date, description, updated_at)
  ON core.project TO core_app;
GRANT UPDATE (name, address_or_reference, use_type, storeys, year_built, gross_floor_area_m2,
              notes, updated_at, archived_at)
  ON core.building TO core_app;
GRANT UPDATE (status, surveyor_user_id, surveyor_name, started_on, completed_on, summary,
              updated_at)
  ON core.pre_demolition_survey TO core_app;
GRANT UPDATE (received_at, status, notes, origin_kind, origin_project_id, origin_org_name,
              origin_site_address, origin_contact, origin_external_ref,
              generator_registration_no, transport_document_no, vehicle_registration, haulier,
              declared_material, declared_source_activity, origin_declared_by,
              origin_recorded_by, origin_recorded_at, updated_at, archived_at)
  ON core.incoming_load TO core_app;
GRANT UPDATE (level, zone_or_room, location_note, status, completed_at, voided_at, void_reason,
              updated_at)
  ON core.inspection TO core_app;
GRANT UPDATE (status, sha256, width, height, duration_ms, captured_at, gps_lat, gps_lon,
              rendition_key, rendition_sha256, rendition_width, rendition_height,
              thumbnail_key, updated_at)
  ON core.media_asset TO core_app;
"""

_DOWNGRADE = """
DROP TABLE core.media_asset;
DROP TABLE core.inspection;
DROP TABLE core.weighbridge_record;
DROP TABLE core.incoming_load;
DROP TABLE core.pre_demolition_survey;
DROP TABLE core.building;
DROP TABLE core.project;
DROP TABLE core.site;
DROP FUNCTION core.media_asset_requires_open_inspection();
"""


def _execute_script(sql: str) -> None:
    """Run a multi-statement script in the migration's transaction (see 0001)."""
    driver_connection = op.get_bind().connection.driver_connection
    await_only(driver_connection.execute(sql))


def upgrade() -> None:
    for block in (_FUNCTIONS, _TABLES, _RLS, _GRANTS):
        _execute_script(block)


def downgrade() -> None:
    _execute_script(_DOWNGRADE)
