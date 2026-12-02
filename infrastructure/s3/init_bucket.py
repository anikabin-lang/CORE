# /// script
# requires-python = ">=3.12"
# dependencies = ["boto3>=1.35"]
# ///
"""Create the local bucket and apply its CORS rule. Safe to run repeatedly."""

from __future__ import annotations

import sys
import time

from botocore.exceptions import ClientError, EndpointConnectionError

from s3_settings import S3Settings


def wait_for_s3(client, attempts: int = 30) -> None:
    for i in range(attempts):
        try:
            client.list_buckets()
            return
        except (EndpointConnectionError, ClientError) as exc:
            if i == attempts - 1:
                raise SystemExit(f"S3 endpoint not ready: {exc}") from exc
            time.sleep(2)


def ensure_bucket(client, bucket: str) -> None:
    try:
        client.head_bucket(Bucket=bucket)
        print(f"bucket {bucket}: exists")
        return
    except ClientError as exc:
        if exc.response.get("Error", {}).get("Code") not in {"404", "NoSuchBucket", "NotFound"}:
            raise
    client.create_bucket(Bucket=bucket)
    print(f"bucket {bucket}: created")


def apply_cors(client, bucket: str, origins: tuple[str, ...]) -> None:
    rules = {
        "CORSRules": [
            {
                "AllowedOrigins": list(origins),
                "AllowedMethods": ["GET", "PUT", "HEAD"],
                "AllowedHeaders": ["*"],
                # Browsers need ETag to complete multipart uploads.
                "ExposeHeaders": ["ETag"],
                "MaxAgeSeconds": 3000,
            }
        ]
    }
    client.put_bucket_cors(Bucket=bucket, CORSConfiguration=rules)
    applied = client.get_bucket_cors(Bucket=bucket)["CORSRules"]
    if sorted(applied[0]["AllowedOrigins"]) != sorted(origins):
        raise SystemExit(f"CORS rule did not round-trip: {applied}")
    print(f"bucket {bucket}: CORS allows {', '.join(origins)}")


def main() -> int:
    settings = S3Settings.from_env()
    client = settings.client()
    wait_for_s3(client)
    ensure_bucket(client, settings.bucket)
    apply_cors(client, settings.bucket, settings.cors_allowed_origins)
    return 0


if __name__ == "__main__":
    sys.exit(main())
