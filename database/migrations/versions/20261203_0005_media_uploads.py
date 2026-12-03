"""Media uploads: intent expiry, multipart, verification and processing state.

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-03

Phase 1.1 Task 07 (FILE_STORAGE_AND_MEDIA.md, DATA_FLOW.md §4.5, D-026).

* Two new asset statuses. ``expired``: the upload window closed while the
  asset was still ``pending``. ``cancelled``: the client aborted the upload.
  Moves are enforced by a trigger: ``pending`` -> ``uploaded | rejected |
  expired | cancelled``; ``uploaded`` -> ``deleted``; nothing else. A
  completion therefore can never be accepted once expiry has committed.
* ``upload_expires_at`` (the end of the upload window; the
  ``media_pending_expiry`` job is due then), multipart state, ``verified_at``
  (set when the server has hashed the stored object), ``rejection_code`` and
  ``objects_removed_at`` (set once expiry has deleted the object and aborted
  any multipart upload).
* Processing: ``processing_status`` (``queued | succeeded | failed |
  not_applicable``), its error code and time, and the thumbnail's SHA-256 and
  size. Rendition and thumbnail keys must sit under the asset's own
  ``renditions/`` prefix (each execution writes its own sub-prefix).
* Once an asset has left ``pending`` its verified content (``sha256``,
  ``verified_at``) never changes.

No environment holds media rows before this revision (Task 05 had no endpoint
creating media), so the new CHECKs are validated immediately.
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op
from sqlalchemy.util import await_only

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_CODE = "'^[a-z][a-z0-9_]{0,63}$'"
_PREFIX = "'orgs/' || organization_id::text || '/media/' || id::text || '/renditions/'"

_UPGRADE = f"""
ALTER TABLE core.media_asset DROP CONSTRAINT media_asset_status_check;
ALTER TABLE core.media_asset ADD CONSTRAINT media_asset_status_check CHECK
  (status IN ('pending', 'uploaded', 'rejected', 'expired', 'cancelled', 'deleted'));

ALTER TABLE core.media_asset
  ADD COLUMN upload_expires_at   timestamptz,
  ADD COLUMN multipart_upload_id text CHECK (pg_catalog.length(multipart_upload_id) <= 1024),
  ADD COLUMN multipart_part_size integer
    CHECK (multipart_part_size BETWEEN 5242880 AND 1073741824),
  ADD COLUMN verified_at         timestamptz,
  ADD COLUMN rejection_code      text CHECK (rejection_code ~ {_CODE}),
  ADD COLUMN objects_removed_at  timestamptz,
  ADD COLUMN processing_status   text
    CHECK (processing_status IN ('queued', 'succeeded', 'failed', 'not_applicable')),
  ADD COLUMN processing_error_code text CHECK (processing_error_code ~ {_CODE}),
  ADD COLUMN processed_at        timestamptz,
  ADD COLUMN thumbnail_sha256    bytea CHECK (pg_catalog.octet_length(thumbnail_sha256) = 32),
  ADD COLUMN thumbnail_width     integer CHECK (thumbnail_width > 0),
  ADD COLUMN thumbnail_height    integer CHECK (thumbnail_height > 0);

ALTER TABLE core.media_asset
  ADD CONSTRAINT media_asset_pending_has_window CHECK
    (status <> 'pending' OR upload_expires_at IS NOT NULL),
  ADD CONSTRAINT media_asset_uploaded_is_verified CHECK
    (status <> 'uploaded' OR (verified_at IS NOT NULL AND processing_status IS NOT NULL)),
  ADD CONSTRAINT media_asset_rejected_has_code CHECK
    ((status = 'rejected') = (rejection_code IS NOT NULL)),
  ADD CONSTRAINT media_asset_multipart_pair CHECK
    (multipart_upload_id IS NULL OR multipart_part_size IS NOT NULL),
  ADD CONSTRAINT media_asset_processing_failed_has_code CHECK
    ((processing_status = 'failed') = (processing_error_code IS NOT NULL)),
  ADD CONSTRAINT media_asset_rendition_key_scoped CHECK
    (rendition_key IS NULL OR pg_catalog.starts_with(rendition_key, {_PREFIX})),
  ADD CONSTRAINT media_asset_thumbnail_key_scoped CHECK
    (thumbnail_key IS NULL OR pg_catalog.starts_with(thumbnail_key, {_PREFIX}));

-- Asset status machine (DATA_FLOW.md §4.5).
CREATE FUNCTION core.media_asset_guard() RETURNS trigger
  LANGUAGE plpgsql
  SET search_path = pg_catalog, pg_temp
AS $fn$
BEGIN
  IF NEW.status IS DISTINCT FROM OLD.status AND NOT (
       (OLD.status = 'pending'
        AND NEW.status IN ('uploaded', 'rejected', 'expired', 'cancelled'))
    OR (OLD.status = 'uploaded' AND NEW.status = 'deleted')
  ) THEN
    RAISE EXCEPTION 'media asset % cannot move from % to %', OLD.id, OLD.status, NEW.status
      USING ERRCODE = 'object_not_in_prerequisite_state';
  END IF;
  IF OLD.status <> 'pending' AND (NEW.sha256 IS DISTINCT FROM OLD.sha256
                                  OR NEW.verified_at IS DISTINCT FROM OLD.verified_at) THEN
    RAISE EXCEPTION 'media asset %: verified content is fixed', OLD.id
      USING ERRCODE = 'object_not_in_prerequisite_state';
  END IF;
  RETURN NEW;
END
$fn$;
REVOKE ALL ON FUNCTION core.media_asset_guard() FROM PUBLIC;
CREATE TRIGGER media_asset_guard BEFORE UPDATE ON core.media_asset
  FOR EACH ROW EXECUTE FUNCTION core.media_asset_guard();

GRANT UPDATE (multipart_upload_id, multipart_part_size, verified_at, rejection_code,
              objects_removed_at, processing_status, processing_error_code, processed_at,
              thumbnail_sha256, thumbnail_width, thumbnail_height)
  ON core.media_asset TO core_app;
"""

_DOWNGRADE = """
DROP TRIGGER media_asset_guard ON core.media_asset;
DROP FUNCTION core.media_asset_guard();
ALTER TABLE core.media_asset
  DROP CONSTRAINT media_asset_pending_has_window,
  DROP CONSTRAINT media_asset_uploaded_is_verified,
  DROP CONSTRAINT media_asset_rejected_has_code,
  DROP CONSTRAINT media_asset_multipart_pair,
  DROP CONSTRAINT media_asset_processing_failed_has_code,
  DROP CONSTRAINT media_asset_rendition_key_scoped,
  DROP CONSTRAINT media_asset_thumbnail_key_scoped,
  DROP COLUMN upload_expires_at,
  DROP COLUMN multipart_upload_id,
  DROP COLUMN multipart_part_size,
  DROP COLUMN verified_at,
  DROP COLUMN rejection_code,
  DROP COLUMN objects_removed_at,
  DROP COLUMN processing_status,
  DROP COLUMN processing_error_code,
  DROP COLUMN processed_at,
  DROP COLUMN thumbnail_sha256,
  DROP COLUMN thumbnail_width,
  DROP COLUMN thumbnail_height;
-- Fails (as it should) if any asset is expired or cancelled.
ALTER TABLE core.media_asset DROP CONSTRAINT media_asset_status_check;
ALTER TABLE core.media_asset ADD CONSTRAINT media_asset_status_check CHECK
  (status IN ('pending', 'uploaded', 'rejected', 'deleted'));
"""


def _execute_script(sql: str) -> None:
    """Run a multi-statement script in the migration's transaction (see 0001)."""
    driver_connection = op.get_bind().connection.driver_connection
    await_only(driver_connection.execute(sql))


def upgrade() -> None:
    _execute_script(_UPGRADE)


def downgrade() -> None:
    _execute_script(_DOWNGRADE)
