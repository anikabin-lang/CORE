"""Derived images (FILE_STORAGE_AND_MEDIA.md §5). Pure functions: bytes in, bytes out.

For each image: decode (HEIC through pillow-heif), apply the EXIF orientation
so pixels are upright, convert to sRGB (through the embedded ICC profile when
there is one; transparency flattened on white), then encode two JPEGs:

* the **preview**, long edge at most ``MEDIA_PREVIEW_MAX_PX``: the image shown
  in the UI and, from Task 08, the only image sent for inference;
* the **thumbnail**, long edge at most ``MEDIA_THUMBNAIL_MAX_PX``.

Neither carries EXIF, GPS, XMP or an ICC profile (Pillow writes none unless
asked), and neither is ever larger than the original. The original object is
never modified. Capture time and GPS are read from the original's EXIF here;
whether GPS is stored is the organisation's setting.
"""

from __future__ import annotations

import hashlib
import io
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from PIL import ExifTags, Image, ImageCms, ImageOps, UnidentifiedImageError

from app.core.config import Settings

# Recorded on each asset (media_asset.rendition_version) and copied into every
# model-run input as its preprocessing version. Change it whenever the output of
# ``render`` changes (size, colour handling, encoding).
RENDITION_VERSION = "core-preview-1"

_HEIF_REGISTERED = False


def register_heif(enabled: bool) -> None:
    """Teach Pillow to open HEIC/HEIF (once per process)."""
    global _HEIF_REGISTERED
    if enabled and not _HEIF_REGISTERED:
        from pillow_heif import register_heif_opener

        register_heif_opener()
        _HEIF_REGISTERED = True


class ProcessingFailed(Exception):
    """The original cannot be rendered (a fact about the file, not retryable)."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True, slots=True)
class Options:
    preview_max_px: int
    thumbnail_max_px: int
    jpeg_quality: int
    max_pixels: int

    @classmethod
    def from_settings(cls, settings: Settings) -> Options:
        return cls(
            preview_max_px=settings.media_preview_max_px,
            thumbnail_max_px=settings.media_thumbnail_max_px,
            jpeg_quality=settings.media_jpeg_quality,
            max_pixels=settings.media_max_image_pixels,
        )


@dataclass(frozen=True, slots=True)
class Derived:
    data: bytes
    sha256: bytes
    width: int
    height: int
    content_type: str = "image/jpeg"


@dataclass(frozen=True, slots=True)
class Rendered:
    width: int  # the upright original
    height: int
    preview: Derived
    thumbnail: Derived
    captured_at: datetime | None
    gps: tuple[Decimal, Decimal] | None


_SRGB = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB"))


def render(data: bytes, options: Options) -> Rendered:
    Image.MAX_IMAGE_PIXELS = options.max_pixels
    try:
        with Image.open(io.BytesIO(data)) as source:
            if source.width * source.height > options.max_pixels:
                raise ProcessingFailed("image_too_large")
            exif = source.getexif()
            upright = ImageOps.exif_transpose(source)
            upright.load()
            rgb = _to_srgb(upright)
    except ProcessingFailed:
        raise
    except Image.DecompressionBombError:
        raise ProcessingFailed("image_too_large") from None
    except UnidentifiedImageError, OSError, SyntaxError, ValueError:
        raise ProcessingFailed("image_unreadable") from None
    return Rendered(
        width=rgb.width,
        height=rgb.height,
        preview=_jpeg(rgb, options.preview_max_px, options.jpeg_quality),
        thumbnail=_jpeg(rgb, options.thumbnail_max_px, options.jpeg_quality),
        captured_at=_captured_at(exif),
        gps=_gps(exif),
    )


def _to_srgb(image: Image.Image) -> Image.Image:
    icc = image.info.get("icc_profile")
    if image.mode in ("RGBA", "LA", "PA") or (image.mode == "P" and "transparency" in image.info):
        rgba = image.convert("RGBA")
        flat = Image.new("RGB", rgba.size, (255, 255, 255))
        flat.paste(rgba, mask=rgba.getchannel("A"))
        image = flat
    if icc:
        try:
            source = ImageCms.ImageCmsProfile(io.BytesIO(icc))
            converted = ImageCms.profileToProfile(image, source, _SRGB, outputMode="RGB")
            if converted is not None:
                return converted
        except ImageCms.PyCMSError, OSError:
            pass  # an unusable profile: treat the pixels as sRGB
    return image.convert("RGB")


def _jpeg(image: Image.Image, max_px: int, quality: int) -> Derived:
    copy = image.copy()
    copy.thumbnail((max_px, max_px), Image.Resampling.LANCZOS)  # never enlarges
    buffer = io.BytesIO()
    # No exif=, icc_profile= or xmp= arguments: the output carries no metadata.
    copy.save(buffer, "JPEG", quality=quality, optimize=True)
    data = buffer.getvalue()
    return Derived(data, hashlib.sha256(data).digest(), copy.width, copy.height)


def _captured_at(exif: Image.Exif) -> datetime | None:
    """DateTimeOriginal, only when EXIF also gives its UTC offset."""
    details = exif.get_ifd(ExifTags.IFD.Exif)
    raw = details.get(ExifTags.Base.DateTimeOriginal)
    offset = details.get(ExifTags.Base.OffsetTimeOriginal)
    if not isinstance(raw, str) or not isinstance(offset, str):
        return None
    try:
        local = datetime.strptime(raw.strip(), "%Y:%m:%d %H:%M:%S")
        sign = -1 if offset.startswith("-") else 1
        hours, minutes = offset.strip("+-").split(":")
        tz = timezone(sign * timedelta(hours=int(hours), minutes=int(minutes)))
    except ValueError:
        return None
    return local.replace(tzinfo=tz)


def _gps(exif: Image.Exif) -> tuple[Decimal, Decimal] | None:
    info = exif.get_ifd(ExifTags.IFD.GPSInfo)
    try:
        lat = _degrees(info[ExifTags.GPS.GPSLatitude], info[ExifTags.GPS.GPSLatitudeRef], "S")
        lon = _degrees(info[ExifTags.GPS.GPSLongitude], info[ExifTags.GPS.GPSLongitudeRef], "W")
    except KeyError, TypeError, ValueError, ZeroDivisionError:
        return None
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return None
    return lat, lon


def _degrees(dms: tuple[float, float, float], ref: str, negative: str) -> Decimal:
    degrees, minutes, seconds = (float(v) for v in dms)
    value = Decimal(str(degrees + minutes / 60 + seconds / 3600)).quantize(Decimal("0.000001"))
    return -value if ref.strip().upper() == negative else value
