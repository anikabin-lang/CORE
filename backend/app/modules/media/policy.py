"""What may be uploaded, how, and where it is stored (FILE_STORAGE_AND_MEDIA.md §2-§4).

All limits come from ``Settings``; nothing else in the application hard-codes
them. Object keys are built only here, from server-generated ids: clients
never name a bucket or a key.
"""

from __future__ import annotations

import math
import uuid
from dataclasses import dataclass
from typing import Literal

from app.core.config import Settings

MediaKind = Literal["image", "video", "document"]

_IMAGES = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp"}
_HEIC = {"image/heic": "heic"}
_VIDEOS = {"video/mp4": "mp4", "video/quicktime": "mov"}
_DOCUMENTS = {"application/pdf": "pdf"}

# Content types the rendition job processes (images, including photographed
# documents). Everything else is stored as is: processing "not_applicable".
RENDERABLE = frozenset({*_IMAGES, *_HEIC})
VIDEO_TYPES = frozenset(_VIDEOS)


@dataclass(frozen=True, slots=True)
class MediaPolicy:
    types: dict[MediaKind, dict[str, str]]  # kind -> content type -> extension
    max_bytes: dict[MediaKind, int]
    max_files: int
    multipart_threshold: int
    part_size: int
    upload_window_s: int
    upload_url_ttl_s: int
    download_url_ttl_s: int

    @classmethod
    def from_settings(cls, settings: Settings) -> MediaPolicy:
        images = _IMAGES | (_HEIC if settings.media_heic_enabled else {})
        return cls(
            types={"image": images, "video": dict(_VIDEOS), "document": _DOCUMENTS | images},
            max_bytes={
                "image": settings.media_max_image_bytes,
                "video": settings.media_max_video_bytes,
                "document": settings.media_max_document_bytes,
            },
            max_files=settings.media_max_files_per_intent,
            multipart_threshold=settings.media_multipart_threshold_bytes,
            part_size=settings.media_multipart_part_bytes,
            upload_window_s=settings.media_upload_window_s,
            upload_url_ttl_s=settings.media_upload_url_ttl_s,
            download_url_ttl_s=settings.media_download_url_ttl_s,
        )

    def default_kind(self, content_type: str, *, for_load: bool) -> MediaKind | None:
        """Loose load files are documents; otherwise the type decides."""
        if for_load:
            return "document"
        for kind in ("image", "video", "document"):
            if content_type in self.types[kind]:
                return kind
        return None

    def multipart(self, byte_size: int) -> bool:
        return byte_size > self.multipart_threshold

    def part_count(self, byte_size: int) -> int:
        return math.ceil(byte_size / self.part_size)

    def part_sizes(self, byte_size: int, part_size: int) -> list[int]:
        """The planned size of each part (all full but the last)."""
        count = math.ceil(byte_size / part_size)
        return [part_size] * (count - 1) + [byte_size - part_size * (count - 1)]


def original_key(org_id: uuid.UUID, media_id: uuid.UUID, extension: str) -> str:
    return f"orgs/{org_id}/media/{media_id}/original.{extension}"


def rendition_prefix(org_id: uuid.UUID, media_id: uuid.UUID, execution_id: uuid.UUID) -> str:
    """Outputs of one job execution: a stale execution can only ever write here,
    never over the outputs another execution made authoritative."""
    return f"orgs/{org_id}/media/{media_id}/renditions/{execution_id}/"
