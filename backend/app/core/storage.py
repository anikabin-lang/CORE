"""Object storage through the S3 API only (FILE_STORAGE_AND_MEDIA.md, D-009, D-026).

* Every setting comes from ``S3_*`` (``Settings``), so any S3-compatible store
  can be substituted. SeaweedFS is the local default.
* **Two clients.** ``api`` makes this process's own calls at
  ``S3_ENDPOINT_URL`` (the internal endpoint in containers). ``browser`` only
  signs URLs, for ``S3_PUBLIC_ENDPOINT_URL``: signatures are bound to the host
  name, so a URL for the browser must be signed for the host the browser uses.
* boto3 is blocking. Every network call runs in a worker thread under this
  module's own ``CapacityLimiter`` (``S3_MAX_CONCURRENCY``), never the default
  pool that password hashing uses, and never while a database transaction is
  open (callers' rule, BACKEND_GUIDELINES §5).
* Nothing here logs keys or URLs; signed URLs are credentials.

Original uploads are **write-once**: every PUT URL and every multipart
completion carries ``If-None-Match: *``, so verified bytes can never be
replaced by a still-valid URL.
"""

from __future__ import annotations

import contextlib
import functools
import hashlib
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import anyio
import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

from app.core.config import Settings

HEAD_BYTES = 64  # enough to recognise every accepted file type
_CHUNK = 1024 * 1024


class StorageError(Exception):
    """Storage failed or is unreachable (retryable). Never carries the key or URL."""


class ObjectMissing(StorageError):
    """No object at the key."""


class UploadMissing(StorageError):
    """No such multipart upload (aborted, completed or never created)."""


class ObjectExists(StorageError):
    """A write-once write found an object already there (412)."""


@dataclass(frozen=True, slots=True)
class Part:
    number: int
    size: int
    etag: str


@dataclass(frozen=True, slots=True)
class StoredObject:
    """What the server measured by reading the object itself."""

    size: int  # bytes read; ``max_bytes + 1`` means "larger than allowed"
    sha256: bytes
    head: bytes  # the first HEAD_BYTES bytes, for type recognition
    content_type: str | None  # as stored by the PUT (signed into the URL)


def _code(exc: ClientError) -> str:
    error: dict[str, Any] = exc.response.get("Error", {})
    return str(error.get("Code", ""))


def _translate(exc: Exception) -> StorageError:
    if isinstance(exc, ClientError):
        code = _code(exc)
        if code in ("NoSuchKey", "404", "NotFound"):
            return ObjectMissing(code)
        if code == "NoSuchUpload":
            return UploadMissing(code)
        if code in ("PreconditionFailed", "412"):
            return ObjectExists(code)
        return StorageError(code or "client_error")
    return StorageError(type(exc).__name__)


class ObjectStorage:
    def __init__(self, settings: Settings, *, bucket: str | None = None) -> None:
        if not settings.storage_configured:
            raise ValueError("object storage is not configured (S3_* settings)")
        assert settings.s3_access_key_id is not None
        assert settings.s3_secret_access_key is not None
        self.bucket: str = bucket or str(settings.s3_bucket)
        config = Config(
            signature_version="s3v4",
            s3={"addressing_style": settings.s3_addressing_style},
            connect_timeout=settings.s3_connect_timeout_s,
            read_timeout=settings.s3_read_timeout_s,
            retries={"max_attempts": 3, "mode": "standard"},
            # No SDK-added CRC headers: they would be signed into browser URLs.
            request_checksum_calculation="when_required",
            response_checksum_validation="when_required",
        )
        session = boto3.session.Session(
            aws_access_key_id=settings.s3_access_key_id.get_secret_value(),
            aws_secret_access_key=settings.s3_secret_access_key.get_secret_value(),
            region_name=settings.s3_region,
        )
        self.api = session.client("s3", endpoint_url=settings.s3_endpoint_url, config=config)
        self.browser = session.client(
            "s3", endpoint_url=settings.s3_public_endpoint_url, config=config
        )
        self._limiter = anyio.CapacityLimiter(settings.s3_max_concurrency)

    @classmethod
    def from_settings(cls, settings: Settings) -> ObjectStorage | None:
        return cls(settings) if settings.storage_configured else None

    async def _run[T](self, fn: Callable[..., T], /, *args: Any, **kwargs: Any) -> T:
        try:
            return await anyio.to_thread.run_sync(
                functools.partial(fn, *args, **kwargs), limiter=self._limiter
            )
        except (ClientError, BotoCoreError, OSError) as exc:
            raise _translate(exc) from None

    # ------------------------------------------------------------ signing (local)

    def presign_put(self, key: str, content_type: str, byte_size: int, ttl_s: int) -> str:
        """A single PUT of exactly ``byte_size`` bytes of ``content_type``, write-once."""
        url: str = self.browser.generate_presigned_url(
            "put_object",
            Params={
                "Bucket": self.bucket,
                "Key": key,
                "ContentType": content_type,
                "ContentLength": byte_size,
                "IfNoneMatch": "*",
            },
            ExpiresIn=ttl_s,
        )
        return url

    def presign_part(
        self, key: str, upload_id: str, part_number: int, byte_size: int, ttl_s: int
    ) -> str:
        url: str = self.browser.generate_presigned_url(
            "upload_part",
            Params={
                "Bucket": self.bucket,
                "Key": key,
                "UploadId": upload_id,
                "PartNumber": part_number,
                "ContentLength": byte_size,
            },
            ExpiresIn=ttl_s,
        )
        return url

    def presign_get(self, key: str, ttl_s: int) -> str:
        url: str = self.browser.generate_presigned_url(
            "get_object", Params={"Bucket": self.bucket, "Key": key}, ExpiresIn=ttl_s
        )
        return url

    def presign_get_for_service(self, key: str, ttl_s: int) -> str:
        """A GET URL for a server-side fetcher, signed for ``S3_ENDPOINT_URL``
        (the endpoint this process reaches). The in-process mock inference
        service and the local HTTP service use it. An inference container on the
        Compose network would need ``S3_INTERNAL_ENDPOINT_URL`` instead."""
        url: str = self.api.generate_presigned_url(
            "get_object", Params={"Bucket": self.bucket, "Key": key}, ExpiresIn=ttl_s
        )
        return url

    # ------------------------------------------------------------ network calls

    async def create_multipart(self, key: str, content_type: str) -> str:
        response = await self._run(
            self.api.create_multipart_upload, Bucket=self.bucket, Key=key, ContentType=content_type
        )
        return str(response["UploadId"])

    async def list_parts(self, key: str, upload_id: str) -> list[Part]:
        def _list() -> list[Part]:
            parts: list[Part] = []
            marker = 0
            while True:
                page = self.api.list_parts(
                    Bucket=self.bucket, Key=key, UploadId=upload_id, PartNumberMarker=marker
                )
                parts += [
                    Part(int(p["PartNumber"]), int(p["Size"]), str(p["ETag"]))
                    for p in page.get("Parts", [])
                ]
                if not page.get("IsTruncated"):
                    return parts
                marker = int(page["NextPartNumberMarker"])

        return await self._run(_list)

    async def complete_multipart(self, key: str, upload_id: str, parts: list[Part]) -> None:
        await self._run(
            self.api.complete_multipart_upload,
            Bucket=self.bucket,
            Key=key,
            UploadId=upload_id,
            IfNoneMatch="*",
            MultipartUpload={"Parts": [{"PartNumber": p.number, "ETag": p.etag} for p in parts]},
        )

    async def abort_multipart(self, key: str, upload_id: str) -> None:
        with contextlib.suppress(UploadMissing):  # already gone: aborting is idempotent
            await self._run(
                self.api.abort_multipart_upload, Bucket=self.bucket, Key=key, UploadId=upload_id
            )

    async def multipart_uploads_for(self, key: str) -> list[str]:
        """Upload ids of unfinished multipart uploads for exactly ``key``."""

        def _list() -> list[str]:
            ids: list[str] = []
            kwargs: dict[str, Any] = {"Bucket": self.bucket, "Prefix": key}
            while True:
                page = self.api.list_multipart_uploads(**kwargs)
                ids += [str(u["UploadId"]) for u in page.get("Uploads", []) if u["Key"] == key]
                if not page.get("IsTruncated"):
                    return ids
                kwargs |= {
                    "KeyMarker": page["NextKeyMarker"],
                    "UploadIdMarker": page["NextUploadIdMarker"],
                }

        return await self._run(_list)

    async def measure(self, key: str, max_bytes: int) -> StoredObject:
        """Stream the object once: SHA-256, byte count (stops after ``max_bytes + 1``)
        and its first bytes. This, not an ETag or a store-reported checksum, is
        the integrity check (multipart checksums are composite, D-026)."""

        def _measure() -> StoredObject:
            response = self.api.get_object(Bucket=self.bucket, Key=key)
            body = response["Body"]
            digest = hashlib.sha256()
            head = b""
            size = 0
            try:
                for chunk in body.iter_chunks(_CHUNK):
                    if len(head) < HEAD_BYTES:
                        head += chunk[: HEAD_BYTES - len(head)]
                    size += len(chunk)
                    if size > max_bytes:
                        size = max_bytes + 1
                        break
                    digest.update(chunk)
            finally:
                body.close()
            return StoredObject(size, digest.digest(), head, response.get("ContentType"))

        return await self._run(_measure)

    async def download_to_file(self, key: str, dest: Path, max_bytes: int) -> tuple[int, bytes]:
        """Stream an object in chunks to ``dest`` while computing its SHA-256."""

        def _download() -> tuple[int, bytes]:
            response = self.api.get_object(Bucket=self.bucket, Key=key)
            body = response["Body"]
            digest = hashlib.sha256()
            size = 0
            try:
                with dest.open("wb") as out:
                    for chunk in body.iter_chunks(_CHUNK):
                        size += len(chunk)
                        if size > max_bytes:
                            return max_bytes + 1, b""
                        digest.update(chunk)
                        out.write(chunk)
            finally:
                body.close()
            return size, digest.digest()

        return await self._run(_download)

    async def get_bytes(self, key: str, max_bytes: int) -> bytes:
        def _get() -> bytes:
            body = self.api.get_object(Bucket=self.bucket, Key=key)["Body"]
            try:
                data: bytes = body.read(max_bytes + 1)
            finally:
                body.close()
            return data

        return await self._run(_get)

    async def put_bytes(self, key: str, data: bytes, content_type: str) -> None:
        await self._run(
            self.api.put_object, Bucket=self.bucket, Key=key, Body=data, ContentType=content_type
        )

    async def delete(self, key: str) -> None:
        """Delete ``key``; a missing object is not an error (S3 semantics)."""
        with contextlib.suppress(ObjectMissing):
            await self._run(self.api.delete_object, Bucket=self.bucket, Key=key)
