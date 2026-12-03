"""Media test kit: the test bucket, settings, services and sample files.

Uploads go to real SeaweedFS through the signed URLs the API returns, as a
browser would. Sample files are generated in memory; no media is committed.
Multipart is exercised with a 6 MiB threshold and 5 MiB parts (S3's minimum).
"""

from __future__ import annotations

import hashlib
import io
import os
import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

import httpx2
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.core.config import Settings
from app.core.db import Database
from app.core.storage import ObjectStorage
from app.core.tenancy import TenantContext
from app.main import create_app
from app.modules.identity.permissions import Role
from app.modules.media.schemas import UploadInstructions
from app.modules.media.service import MediaService
from tests.integration.authkit import Member, Org, add_member, create_org
from tests.integration.domainkit import Domain, seed_domain
from tests.teststorage import (
    TestStorageNotConfiguredError,
    UnsafeTestBucketError,
    bucket_for_tests,
    prepare_bucket,
    s3_test_values,
)

MIB = 1024 * 1024
MULTIPART_THRESHOLD = 6 * MIB
PART_SIZE = 5 * MIB


def _required() -> bool:
    return os.environ.get("CI", "").lower() == "true" or os.environ.get(
        "CORE_REQUIRE_DB_TESTS", ""
    ) in ("1", "true")


@pytest.fixture(scope="session")
def media_bucket(dev_settings: Settings) -> str:
    """The guarded, emptied test bucket (fails, never skips, when required)."""
    try:
        bucket = bucket_for_tests(dev_settings)
        prepare_bucket(dev_settings, bucket)
    except UnsafeTestBucketError as exc:
        pytest.fail(f"unsafe test bucket configuration: {exc}")
    except TestStorageNotConfiguredError as exc:
        if _required():
            pytest.fail(f"object storage is required for media tests: {exc}")
        pytest.skip(f"object storage not available ({exc}); start the Compose stack")
    return bucket


@pytest.fixture
def media_settings(
    test_database: Any, media_bucket: str, dev_settings: Settings, clean_env: pytest.MonkeyPatch
) -> Settings:
    from tests.integration.conftest import auth_test_settings

    return auth_test_settings(
        test_database,
        **s3_test_values(dev_settings, media_bucket),
        media_multipart_threshold_bytes=MULTIPART_THRESHOLD,
        media_multipart_part_bytes=PART_SIZE,
    )


@pytest.fixture
def storage(media_settings: Settings) -> ObjectStorage:
    return ObjectStorage(media_settings)


@pytest.fixture
def media(app_db: Database, media_settings: Settings, storage: ObjectStorage) -> MediaService:
    return MediaService(app_db, media_settings, storage)


@pytest.fixture
def media_api(media_settings: Settings, outbox: Any) -> Iterator[TestClient]:
    with TestClient(
        create_app(media_settings, email=outbox), raise_server_exceptions=False
    ) as client:
        yield client


@dataclass(frozen=True)
class Tenant:
    org: Org
    admin: Member
    domain: Domain

    @property
    def ctx(self) -> TenantContext:
        return TenantContext(self.org.id, self.admin.user_id, Role.ORG_ADMIN)


async def tenant(db: Database, settings: Settings, label: str) -> Tenant:
    org = await create_org(db, label)
    admin = await add_member(db, settings, org, "org_admin")
    return Tenant(org, admin, await seed_domain(db, org.id, admin.user_id))


@pytest.fixture
async def two_orgs(app_db: Database, media_settings: Settings) -> tuple[Tenant, Tenant]:
    return await tenant(app_db, media_settings, "a"), await tenant(app_db, media_settings, "b")


# ---------------------------------------------------------------- uploading


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def put(item: UploadInstructions | dict[str, Any], data: bytes) -> list[int]:
    """Upload ``data`` the way a browser would (signed PUT or signed parts)."""
    i = item if isinstance(item, UploadInstructions) else UploadInstructions.model_validate(item)
    if i.method == "PUT":
        assert i.upload_url is not None
        return [httpx2.put(i.upload_url, content=data, headers=i.headers).status_code]
    assert i.method == "multipart"
    assert i.parts is not None
    assert i.part_size is not None
    statuses = []
    for part in i.parts:
        start = (part.part_number - 1) * i.part_size
        chunk = data[start : start + part.byte_size]
        statuses.append(httpx2.put(part.upload_url, content=chunk).status_code)
    return statuses


# ------------------------------------------------------------- sample files


def jpeg(
    width: int = 400,
    height: int = 200,
    *,
    orientation: int | None = None,
    gps: bool = False,
    quality: int = 90,
) -> bytes:
    """A JPEG whose left half is red and right half blue (to check rotation)."""
    image = Image.new("RGB", (width, height), (255, 0, 0))
    image.paste((0, 0, 255), (width // 2, 0, width, height))
    exif = Image.Exif()
    exif[0x010F] = "TestCam"  # Make
    if orientation is not None:
        exif[0x0112] = orientation
    if gps:
        info = exif.get_ifd(0x8825)
        info.update({1: "N", 2: (28.0, 36.0, 50.0), 3: "E", 4: (77.0, 12.0, 30.0)})
    buffer = io.BytesIO()
    image.save(buffer, "JPEG", quality=quality, exif=exif.tobytes())
    return buffer.getvalue()


def png(width: int = 64, height: int = 48, *, alpha: bool = False) -> bytes:
    mode = "RGBA" if alpha else "RGB"
    image = Image.new(mode, (width, height), (0, 128, 0, 0) if alpha else (0, 128, 0))
    buffer = io.BytesIO()
    image.save(buffer, "PNG")
    return buffer.getvalue()


def heic(width: int = 300, height: int = 200) -> bytes:
    from pillow_heif import register_heif_opener

    register_heif_opener()
    image = Image.new("RGB", (width, height), (10, 200, 30))
    buffer = io.BytesIO()
    image.save(buffer, "HEIF", quality=80)
    return buffer.getvalue()


def mp4(size: int) -> bytes:
    head = b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isom"
    return head + os.urandom(size - len(head))


def pdf() -> bytes:
    return b"%PDF-1.4\n1 0 obj << /Type /Catalog >> endobj\ntrailer << /Root 1 0 R >>\n%%EOF\n"


def new_key() -> str:
    return f"test-{uuid.uuid4()}"
