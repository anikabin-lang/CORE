"""Rendition processing on in-memory images (no storage)."""

from __future__ import annotations

import io

import pytest
from PIL import Image, ImageCms

from app.modules.media.renditions import Options, ProcessingFailed, render

OPTIONS = Options(preview_max_px=256, thumbnail_max_px=64, jpeg_quality=85, max_pixels=10_000_000)


def encode(image: Image.Image, fmt: str, **kwargs: object) -> bytes:
    buffer = io.BytesIO()
    image.save(buffer, fmt, **kwargs)
    return buffer.getvalue()


def test_sizes_never_enlarge() -> None:
    out = render(encode(Image.new("RGB", (1000, 500), "red"), "JPEG"), OPTIONS)
    assert (out.width, out.height) == (1000, 500)
    assert (out.preview.width, out.preview.height) == (256, 128)
    assert (out.thumbnail.width, out.thumbnail.height) == (64, 32)
    small = render(encode(Image.new("RGB", (40, 20), "red"), "PNG"), OPTIONS)
    assert (small.preview.width, small.thumbnail.width) == (40, 40)


@pytest.mark.parametrize("orientation", [3, 6, 8])
def test_exif_orientation_is_applied(orientation: int) -> None:
    exif = Image.Exif()
    exif[0x0112] = orientation
    data = encode(Image.new("RGB", (200, 100), "red"), "JPEG", exif=exif.tobytes())
    out = render(data, OPTIONS)
    expected = (200, 100) if orientation == 3 else (100, 200)
    assert (out.width, out.height) == expected


def test_capture_time_needs_an_offset() -> None:
    exif = Image.Exif()
    exif.get_ifd(0x8769).update({0x9003: "2026:11:30 14:05:00", 0x9011: "+05:30"})
    out = render(encode(Image.new("RGB", (10, 10)), "JPEG", exif=exif.tobytes()), OPTIONS)
    assert out.captured_at is not None
    assert out.captured_at.isoformat() == "2026-11-30T14:05:00+05:30"
    exif = Image.Exif()
    exif.get_ifd(0x8769).update({0x9003: "2026:11:30 14:05:00"})
    out = render(encode(Image.new("RGB", (10, 10)), "JPEG", exif=exif.tobytes()), OPTIONS)
    assert out.captured_at is None


def test_icc_profiles_are_converted_to_srgb_and_dropped() -> None:
    lab = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB"))
    data = encode(Image.new("RGB", (32, 32), (10, 20, 30)), "JPEG", icc_profile=lab.tobytes())
    out = render(data, OPTIONS)
    preview = Image.open(io.BytesIO(out.preview.data))
    assert preview.mode == "RGB"
    assert "icc_profile" not in preview.info


def test_cmyk_and_grey_become_rgb() -> None:
    for mode in ("CMYK", "L"):
        out = render(encode(Image.new(mode, (16, 16)), "JPEG"), OPTIONS)
        assert Image.open(io.BytesIO(out.preview.data)).mode == "RGB"


def test_unreadable_and_oversized_images_fail() -> None:
    with pytest.raises(ProcessingFailed, match="image_unreadable"):
        render(b"\xff\xd8\xff\xe0" + b"\x00" * 100, OPTIONS)
    with pytest.raises(ProcessingFailed, match="image_unreadable"):
        render(b"not an image", OPTIONS)
    big = encode(Image.new("L", (4000, 3000)), "PNG")
    with pytest.raises(ProcessingFailed, match="image_too_large"):
        render(big, Options(256, 64, 85, max_pixels=1_000_000))
