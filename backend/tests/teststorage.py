"""The dedicated test bucket: configuration and safety guard.

Integration tests never touch the development bucket. They use
``CORE_TEST_S3_BUCKET``, or ``<S3_BUCKET>-test`` when it is unset, on the same
S3 endpoint and credentials as the development settings (``infrastructure/.env``
locally, ``S3_*`` variables in CI).

The guard refuses a bucket whose name does not end in ``-test`` or equals the
development bucket. Only after it passes does setup create the bucket and
empty it (objects and unfinished multipart uploads).
"""

from __future__ import annotations

import os

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

from app.core.config import Settings

ENV_BUCKET = "CORE_TEST_S3_BUCKET"
SUFFIX = "-test"


class UnsafeTestBucketError(Exception):
    pass


class TestStorageNotConfiguredError(Exception):
    pass


def bucket_for_tests(dev: Settings) -> str:
    if not dev.storage_configured:
        raise TestStorageNotConfiguredError("S3_* settings are not configured")
    name = os.environ.get(ENV_BUCKET, "").strip() or f"{dev.s3_bucket}{SUFFIX}"
    if not name.endswith(SUFFIX):
        raise UnsafeTestBucketError(f"test bucket {name!r} must end in {SUFFIX!r}")
    if name == dev.s3_bucket:
        raise UnsafeTestBucketError("the test bucket must differ from S3_BUCKET")
    return name


def s3_test_values(dev: Settings, bucket: str) -> dict[str, object]:
    """The S3 settings for test ``Settings`` (dev endpoint and keys, test bucket)."""
    return {
        "s3_endpoint_url": dev.s3_endpoint_url,
        "s3_public_endpoint_url": dev.s3_public_endpoint_url,
        "s3_internal_endpoint_url": dev.s3_internal_endpoint_url,
        "s3_bucket": bucket,
        "s3_region": dev.s3_region,
        "s3_addressing_style": dev.s3_addressing_style,
        "s3_access_key_id": dev.s3_access_key_id,
        "s3_secret_access_key": dev.s3_secret_access_key,
        "s3_connect_timeout_s": 2.0,
    }


def prepare_bucket(dev: Settings, bucket: str) -> None:
    """Create the (guarded) test bucket if needed and empty it."""
    if not bucket.endswith(SUFFIX) or bucket == dev.s3_bucket:
        raise UnsafeTestBucketError("refusing to empty a bucket that is not a test bucket")
    assert dev.s3_access_key_id is not None
    assert dev.s3_secret_access_key is not None
    client = boto3.client(
        "s3",
        endpoint_url=dev.s3_endpoint_url,
        region_name=dev.s3_region,
        aws_access_key_id=dev.s3_access_key_id.get_secret_value(),
        aws_secret_access_key=dev.s3_secret_access_key.get_secret_value(),
        config=Config(
            signature_version="s3v4",
            s3={"addressing_style": dev.s3_addressing_style},
            connect_timeout=2,
            retries={"max_attempts": 1},
        ),
    )
    try:
        try:
            client.head_bucket(Bucket=bucket)
        except ClientError:
            client.create_bucket(Bucket=bucket)
        for page in client.get_paginator("list_objects_v2").paginate(Bucket=bucket):
            for obj in page.get("Contents", []):
                client.delete_object(Bucket=bucket, Key=obj["Key"])
        for upload in client.list_multipart_uploads(Bucket=bucket).get("Uploads", []):
            client.abort_multipart_upload(
                Bucket=bucket, Key=upload["Key"], UploadId=upload["UploadId"]
            )
    except (BotoCoreError, ClientError, OSError) as exc:
        raise TestStorageNotConfiguredError(f"S3 unavailable: {type(exc).__name__}") from None
