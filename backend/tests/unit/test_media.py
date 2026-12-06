"""Media rules that need no database or storage: policy, sniffing, settings."""

from __future__ import annotations

import shutil
import subprocess
import uuid
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.modules.media.policy import MediaPolicy, original_key, rendition_prefix
from app.modules.media.renditions import Options as RenditionOptions
from app.modules.media.schemas import MediaComplete, UploadFile, UploadIntentCreate
from app.modules.media.sniff import sniff
from app.modules.media.video import (
    VideoProcessingError,
    VideoToolUnavailable,
    compute_timestamps_ms,
    extract_frames,
    probe_video,
)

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


def test_video_timestamps_schedule() -> None:
    assert compute_timestamps_ms(0) == []
    assert compute_timestamps_ms(1200) == [0]
    assert compute_timestamps_ms(4500) == [0, 2000, 4000]
    # 5 minutes = 300s is capped at 24 evenly spaced frames
    long_schedule = compute_timestamps_ms(300_000)
    assert len(long_schedule) == 24
    assert long_schedule[0] == 0
    assert long_schedule[-1] < 300_000


def _make_test_mp4(dest: Path, duration_s: float = 4.5) -> None:
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg is None:
        pytest.skip("ffmpeg not installed in test environment")
    subprocess.run(  # noqa: S603
        [
            ffmpeg,
            "-nostdin",
            "-hide_banner",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            f"testsrc=size=320x240:rate=10:duration={duration_s}",
            "-pix_fmt",
            "yuv420p",
            "-c:v",
            "libx264",
            "-y",
            str(dest),
        ],
        check=True,
    )


def test_probe_and_extract_video_frames(tmp_path: Path) -> None:
    clip = tmp_path / "clip.mp4"
    _make_test_mp4(clip, duration_s=4.5)

    probe = probe_video(clip, max_duration_s=300)
    assert probe.width == 320
    assert probe.height == 240
    assert 4300 <= probe.duration_ms <= 4700

    with pytest.raises(VideoProcessingError, match="video_too_long"):
        probe_video(clip, max_duration_s=4)

    bad = tmp_path / "corrupt.mp4"
    bad.write_bytes(b"not a real video container")
    with pytest.raises(VideoProcessingError, match="video_unreadable"):
        probe_video(bad)

    with pytest.raises(VideoToolUnavailable):
        probe_video(clip, ffprobe_bin="nonexistent-ffprobe-binary-xyz")

    opts = RenditionOptions(
        preview_max_px=1280,
        thumbnail_max_px=256,
        jpeg_quality=85,
        max_pixels=50_000_000,
    )
    frames = extract_frames(clip, probe, tmp_path / "work", options=opts)
    assert [f.frame_index for f in frames] == [0, 1, 2]
    assert [f.timestamp_ms for f in frames] == [0, 2000, 4000]
    for frame in frames:
        assert frame.rendered.preview.data[:3] == b"\xff\xd8\xff"
        assert frame.rendered.thumbnail.data[:3] == b"\xff\xd8\xff"
        assert frame.rendered.captured_at is None
        assert frame.rendered.gps is None
