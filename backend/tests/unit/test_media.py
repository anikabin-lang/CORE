"""Media rules that need no database or storage: policy, sniffing, settings."""

from __future__ import annotations

import uuid
from typing import Any

import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.modules.media.policy import MediaPolicy, original_key, rendition_prefix
from app.modules.media.schemas import MediaComplete, UploadFile, UploadIntentCreate
from app.modules.media.sniff import sniff

MIB = 1024 * 1024


@pytest.fixture(autouse=True)
def _no_settings_env(clean_env: pytest.MonkeyPatch) -> None:
    """CI sets S3_* for the whole job; these tests must not see it."""


def settings(**values: Any) -> Settings:
    return Settings(_env_file=None, **values)


def test_policy_from_settings() -> None:
    policy = MediaPolicy.from_settings(settings())
    assert policy.max_bytes == {"image": 25 * MIB, "video": 500 * MIB, "document": 25 * MIB}
    assert policy.default_kind("image/jpeg", for_load=False) == "image"
    assert policy.default_kind("video/quicktime", for_load=False) == "video"
    assert policy.default_kind("application/pdf", for_load=False) == "document"
    assert policy.default_kind("image/jpeg", for_load=True) == "document"
    assert policy.default_kind("application/zip", for_load=False) is None
    assert policy.types["document"]["image/heic"] == "heic"
    assert (
        "image/heic"
        not in MediaPolicy.from_settings(settings(media_heic_enabled=False)).types["image"]
    )


def test_multipart_plan() -> None:
    policy = MediaPolicy.from_settings(settings())
    assert not policy.multipart(16 * MIB)
    assert policy.multipart(16 * MIB + 1)
    assert policy.part_sizes(40 * MIB, 16 * MIB) == [16 * MIB, 16 * MIB, 8 * MIB]
    assert policy.part_sizes(32 * MIB, 16 * MIB) == [16 * MIB, 16 * MIB]
    assert policy.part_count(500 * MIB) == 32


def test_keys_are_server_generated_and_scoped() -> None:
    org, media, execution = uuid.uuid7(), uuid.uuid7(), uuid.uuid7()
    assert original_key(org, media, "jpg") == f"orgs/{org}/media/{media}/original.jpg"
    assert rendition_prefix(org, media, execution) == (
        f"orgs/{org}/media/{media}/renditions/{execution}/"
    )


@pytest.mark.parametrize(
    ("head", "expected"),
    [
        (b"\xff\xd8\xff\xe0\x00\x10JFIF", "image/jpeg"),
        (b"\x89PNG\r\n\x1a\n\x00\x00", "image/png"),
        (b"RIFF\x00\x00\x00\x00WEBPVP8 ", "image/webp"),
        (b"\x00\x00\x00\x18ftypheic\x00\x00\x00\x00", "image/heic"),
        (b"\x00\x00\x00\x18ftypmif1\x00\x00\x00\x00", "image/heic"),
        (b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00", "video/mp4"),
        (b"\x00\x00\x00\x14ftypqt  \x00\x00\x00\x00", "video/quicktime"),
        (b"\x00\x00\x00\x08wide\x00\x00\x00\x00", "video/quicktime"),
        (b"%PDF-1.7\n", "application/pdf"),
        (b"PK\x03\x04", None),
        (b"", None),
    ],
)
def test_sniff(head: bytes, expected: str | None) -> None:
    assert sniff(head) == expected


def test_request_shapes() -> None:
    with pytest.raises(ValidationError):  # no owner
        UploadIntentCreate(files=[UploadFile(content_type="image/jpeg", byte_size=1)])
    with pytest.raises(ValidationError):  # clients never name keys or buckets
        UploadIntentCreate.model_validate(
            {"inspection_id": str(uuid.uuid7()), "files": [], "storage_key": "x"}
        )
    with pytest.raises(ValidationError):
        UploadFile(content_type="image/jpeg", byte_size=0)
    assert UploadFile(content_type=" IMAGE/JPEG ", byte_size=1).content_type == "image/jpeg"
    assert MediaComplete(sha256="AB" * 32).sha256 == "ab" * 32
    with pytest.raises(ValidationError):
        MediaComplete(sha256="xyz")


@pytest.mark.parametrize(
    "values",
    [
        {"media_multipart_part_bytes": 32 * MIB, "media_multipart_threshold_bytes": 16 * MIB},
        {"media_multipart_part_bytes": 1 * MIB},
        {"media_thumbnail_max_px": 4000, "media_preview_max_px": 1000},
        {"media_max_video_bytes": 10_000 * 16 * MIB + 1},
    ],
)
def test_invalid_media_settings(values: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        settings(**values)


def test_storage_is_configured_only_with_every_s3_setting() -> None:
    assert not settings().storage_configured
    full = settings(
        s3_endpoint_url="http://localhost:8333",
        s3_public_endpoint_url="http://localhost:8333",
        s3_bucket="b",
        s3_access_key_id="k",
        s3_secret_access_key="s",
    )
    assert full.storage_configured
    assert "s" not in repr(full.s3_secret_access_key)
