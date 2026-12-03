# /// script
# requires-python = ">=3.12"
# dependencies = ["boto3>=1.35"]
# ///
"""S3 compatibility checks for CORE's local object storage.

Run through infrastructure/scripts/check-local-env.sh, which calls the roles
in order:

  host       run on the developer machine; behaves like the browser and the API
  container  run inside the s3-tools container; behaves like the inference service
  cleanup    run on the host; deletes the objects written by this run

Only the S3 API (boto3) and plain HTTP (urllib) are used, so the same checks
apply to any S3-compatible service. Essential checks fail the run.
Informational checks are reported but never fail it.
"""

from __future__ import annotations

import argparse
import hashlib
import sys
import urllib.error
import urllib.parse
import urllib.request
import uuid
from dataclasses import dataclass, field

from botocore.exceptions import ClientError

from s3_settings import S3Settings

PREFIX = "compat-checks"
MIB = 1024 * 1024


# --------------------------------------------------------------------------- helpers


@dataclass
class Report:
    rows: list[tuple[str, str, str, str]] = field(default_factory=list)

    def record(self, name: str, ok: bool, detail: str = "", essential: bool = True) -> bool:
        status = "PASS" if ok else ("FAIL" if essential else "WARN")
        self.rows.append((status, "essential" if essential else "info", name, detail))
        print(f"[{status}] {name}" + (f" — {detail}" if detail else ""), flush=True)
        return ok

    def check(self, name: str, fn, essential: bool = True) -> None:
        try:
            ok, detail = fn()
        except Exception as exc:  # noqa: BLE001 - a crash is a failed check
            ok, detail = False, f"{type(exc).__name__}: {exc}"
        self.record(name, ok, detail, essential)

    @property
    def failed(self) -> bool:
        return any(r[0] == "FAIL" for r in self.rows)


@dataclass
class HttpResult:
    status: int
    headers: dict[str, str]
    body: bytes


def http(method: str, url: str, data: bytes | None = None, headers: dict[str, str] | None = None) -> HttpResult:
    req = urllib.request.Request(url, data=data, method=method, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return HttpResult(resp.status, {k.lower(): v for k, v in resp.headers.items()}, resp.read())
    except urllib.error.HTTPError as exc:
        return HttpResult(exc.code, {k.lower(): v for k, v in exc.headers.items()}, exc.read())


def payload(run_id: str, size: int) -> bytes:
    """Deterministic bytes, so another process can verify them without sharing state."""
    seed = hashlib.sha256(run_id.encode()).digest()
    return (seed * (size // len(seed) + 1))[:size]


def key_for(run_id: str, name: str) -> str:
    return f"{PREFIX}/{run_id}/{name}"


# --------------------------------------------------------------------------- host role


def run_host(settings: S3Settings, run_id: str, report: Report) -> None:
    api = settings.client()                                  # the API's own calls
    browser = settings.client(settings.public_endpoint_url)  # signs URLs for the browser
    bucket = settings.bucket
    origin = settings.cors_allowed_origins[0]
    other_origin = "http://not-allowed.example"
    body = payload(run_id, 256 * 1024)
    put_key = key_for(run_id, "upload.jpg")

    def bucket_reachable():
        api.head_bucket(Bucket=bucket)
        return True, f"{settings.endpoint_url} bucket={bucket}"

    report.check("connectivity: bucket reachable", bucket_reachable)

    put_url = browser.generate_presigned_url(
        "put_object",
        Params={"Bucket": bucket, "Key": put_key, "ContentType": "image/jpeg"},
        ExpiresIn=900,
    )

    def path_style():
        parsed = urllib.parse.urlparse(put_url)
        public = urllib.parse.urlparse(settings.public_endpoint_url)
        ok = parsed.netloc == public.netloc and parsed.path.startswith(f"/{bucket}/")
        return ok, f"{parsed.scheme}://{parsed.netloc}{parsed.path}"

    report.check("path-style addressing in presigned URL", path_style)

    def preflight_allowed():
        r = http("OPTIONS", put_url, headers={
            "Origin": origin,
            "Access-Control-Request-Method": "PUT",
            "Access-Control-Request-Headers": "content-type",
        })
        acao = r.headers.get("access-control-allow-origin", "")
        methods = r.headers.get("access-control-allow-methods", "")
        ok = r.status in (200, 204) and acao in (origin, "*") and "PUT" in methods.upper()
        return ok, f"status={r.status} allow-origin={acao!r} allow-methods={methods!r}"

    report.check("CORS preflight (OPTIONS) for allowed origin", preflight_allowed)

    def preflight_disallowed():
        r = http("OPTIONS", put_url, headers={
            "Origin": other_origin,
            "Access-Control-Request-Method": "PUT",
            "Access-Control-Request-Headers": "content-type",
        })
        acao = r.headers.get("access-control-allow-origin", "")
        ok = acao not in (other_origin, "*")
        return ok, f"status={r.status} allow-origin={acao!r} (expected no grant)"

    report.check("CORS preflight rejects an unlisted origin", preflight_disallowed, essential=False)

    def presigned_put():
        r = http("PUT", put_url, data=body, headers={"Content-Type": "image/jpeg", "Origin": origin})
        acao = r.headers.get("access-control-allow-origin", "")
        ok = r.status == 200 and acao in (origin, "*")
        return ok, f"status={r.status} allow-origin={acao!r} etag={r.headers.get('etag')!r}"

    report.check("presigned PUT with signed Content-Type (browser origin)", presigned_put)

    def wrong_content_type():
        r = http("PUT", put_url, data=b"x", headers={"Content-Type": "text/plain", "Origin": origin})
        return r.status == 403, f"status={r.status} (expected 403 SignatureDoesNotMatch)"

    report.check("presigned PUT rejects a different Content-Type", wrong_content_type)

    def head_object():
        h = api.head_object(Bucket=bucket, Key=put_key)
        ok = h["ContentLength"] == len(body) and h.get("ContentType") == "image/jpeg"
        return ok, f"ContentLength={h['ContentLength']} ContentType={h.get('ContentType')!r}"

    report.check("HEAD returns content length and type", head_object)

    def presigned_get_host():
        url = browser.generate_presigned_url("get_object", Params={"Bucket": bucket, "Key": put_key}, ExpiresIn=600)
        r = http("GET", url, headers={"Origin": origin})
        ok = r.status == 200 and r.body == body
        return ok, f"status={r.status} bytes={len(r.body)} allow-origin={r.headers.get('access-control-allow-origin')!r}"

    report.check("presigned GET from host (public endpoint)", presigned_get_host)

    def host_bound_signature():
        parsed = urllib.parse.urlparse(put_url)
        swapped_host = "127.0.0.1" if parsed.hostname != "127.0.0.1" else "localhost"
        netloc = f"{swapped_host}:{parsed.port}" if parsed.port else swapped_host
        get_url = browser.generate_presigned_url("get_object", Params={"Bucket": bucket, "Key": put_key}, ExpiresIn=600)
        rewritten = urllib.parse.urlparse(get_url)._replace(netloc=netloc).geturl()
        r = http("GET", rewritten)
        return r.status == 403, (
            f"status={r.status} after rewriting host to {netloc} "
            "(403 shows signatures are host-bound, so public and internal URLs must be signed separately)"
        )

    report.check("signature is bound to the signed host", host_bound_signature, essential=False)

    # Multipart upload, browser-style: parts PUT through presigned URLs.
    mp_key = key_for(run_id, "multipart.bin")
    part1 = payload(run_id + "-p1", 5 * MIB)
    part2 = payload(run_id + "-p2", 1 * MIB + 123)

    def multipart_complete():
        upload_id = api.create_multipart_upload(Bucket=bucket, Key=mp_key, ContentType="video/mp4")["UploadId"]
        etags = []
        for number, data in ((1, part1), (2, part2)):
            url = browser.generate_presigned_url(
                "upload_part",
                Params={"Bucket": bucket, "Key": mp_key, "UploadId": upload_id, "PartNumber": number},
                ExpiresIn=900,
            )
            r = http("PUT", url, data=data, headers={"Origin": origin})
            if r.status != 200:
                return False, f"part {number}: status={r.status} {r.body[:200]!r}"
            etag = r.headers.get("etag")
            exposed = r.headers.get("access-control-expose-headers", "")
            if not etag:
                return False, f"part {number}: no ETag header"
            if "etag" not in exposed.lower():
                return False, f"part {number}: ETag not exposed to the browser (expose-headers={exposed!r})"
            etags.append({"PartNumber": number, "ETag": etag})
        api.complete_multipart_upload(Bucket=bucket, Key=mp_key, UploadId=upload_id, MultipartUpload={"Parts": etags})
        h = api.head_object(Bucket=bucket, Key=mp_key)
        got = api.get_object(Bucket=bucket, Key=mp_key)["Body"].read()
        ok = h["ContentLength"] == len(part1) + len(part2) and got == part1 + part2
        return ok, f"2 parts via presigned URLs, ETag exposed, size={h['ContentLength']}, content verified"

    report.check("multipart: create, presigned upload part, complete", multipart_complete)

    def multipart_abort():
        abort_key = key_for(run_id, "aborted.bin")
        upload_id = api.create_multipart_upload(Bucket=bucket, Key=abort_key)["UploadId"]
        api.upload_part(Bucket=bucket, Key=abort_key, UploadId=upload_id, PartNumber=1, Body=part1)
        api.abort_multipart_upload(Bucket=bucket, Key=abort_key, UploadId=upload_id)
        listed = api.list_multipart_uploads(Bucket=bucket, Prefix=abort_key).get("Uploads", [])
        still_listed = any(u["UploadId"] == upload_id for u in listed)
        try:
            api.list_parts(Bucket=bucket, Key=abort_key, UploadId=upload_id)
            parts_gone = False
        except ClientError as exc:
            parts_gone = exc.response["Error"]["Code"] in {"NoSuchUpload", "404"}
        try:
            api.head_object(Bucket=bucket, Key=abort_key)
            object_absent = False
        except ClientError:
            object_absent = True
        ok = not still_listed and parts_gone and object_absent
        return ok, f"listed_after_abort={still_listed} list_parts_NoSuchUpload={parts_gone} object_absent={object_absent}"

    report.check("multipart: abort", multipart_abort)

    # Media upload guarantees (Task 07, D-026): write-once originals, exact
    # signed lengths, server-listed parts. The backend relies on all of them.
    once_key = key_for(run_id, "write-once.jpg")

    def conditional_put():
        url = browser.generate_presigned_url(
            "put_object",
            Params={"Bucket": bucket, "Key": once_key, "ContentType": "image/jpeg",
                    "ContentLength": len(body), "IfNoneMatch": "*"},
            ExpiresIn=900,
        )
        headers = {"Content-Type": "image/jpeg", "If-None-Match": "*", "Origin": origin}
        first = http("PUT", url, data=body, headers=headers)
        second = http("PUT", url, data=bytes(reversed(body)), headers=headers)
        kept = api.get_object(Bucket=bucket, Key=once_key)["Body"].read() == body
        ok = first.status == 200 and second.status == 412 and kept
        return ok, f"first={first.status} overwrite={second.status} original_kept={kept}"

    report.check("write-once presigned PUT (If-None-Match: *)", conditional_put)

    def signed_length():
        url = browser.generate_presigned_url(
            "put_object",
            Params={"Bucket": bucket, "Key": key_for(run_id, "length.bin"), "ContentLength": 1000},
            ExpiresIn=900,
        )
        r = http("PUT", url, data=b"x" * 999)
        return r.status == 403, f"wrong length refused with {r.status}"

    report.check("presigned PUT enforces the signed Content-Length", signed_length)

    def listed_parts_and_conditional_complete():
        key = key_for(run_id, "listed.bin")
        upload_id = api.create_multipart_upload(Bucket=bucket, Key=key)["UploadId"]
        for number, data in ((1, part1), (2, part2)):
            url = browser.generate_presigned_url(
                "upload_part",
                Params={"Bucket": bucket, "Key": key, "UploadId": upload_id,
                        "PartNumber": number, "ContentLength": len(data)},
                ExpiresIn=900,
            )
            r = http("PUT", url, data=data)
            if r.status != 200:
                return False, f"part {number}: status={r.status}"
        parts = api.list_parts(Bucket=bucket, Key=key, UploadId=upload_id)["Parts"]
        sizes = [(p["PartNumber"], p["Size"]) for p in parts]
        api.complete_multipart_upload(
            Bucket=bucket, Key=key, UploadId=upload_id, IfNoneMatch="*",
            MultipartUpload={"Parts": [{"PartNumber": p["PartNumber"], "ETag": p["ETag"]} for p in parts]},
        )
        # A second completion onto the existing key must be refused.
        again = api.create_multipart_upload(Bucket=bucket, Key=key)["UploadId"]
        etag = api.upload_part(Bucket=bucket, Key=key, UploadId=again, PartNumber=1, Body=b"tiny")["ETag"]
        try:
            api.complete_multipart_upload(
                Bucket=bucket, Key=key, UploadId=again, IfNoneMatch="*",
                MultipartUpload={"Parts": [{"PartNumber": 1, "ETag": etag}]},
            )
            refused = False
        except ClientError as exc:
            refused = exc.response["Error"]["Code"] in {"PreconditionFailed", "412"}
            api.abort_multipart_upload(Bucket=bucket, Key=key, UploadId=again)
        size = api.head_object(Bucket=bucket, Key=key)["ContentLength"]
        ok = sizes == [(1, len(part1)), (2, len(part2))] and refused and size == len(part1) + len(part2)
        return ok, f"list_parts={sizes} second_complete_refused={refused} size={size}"

    report.check("multipart: list_parts and write-once complete", listed_parts_and_conditional_complete)

    # Object read by the second container.
    def fixture_for_container():
        api.put_object(Bucket=bucket, Key=key_for(run_id, "for-container.bin"), Body=payload(run_id, 64 * 1024))
        return True, key_for(run_id, "for-container.bin")

    report.check("write fixture for second-container GET", fixture_for_container)


# --------------------------------------------------------------------------- container role


def run_container(settings: S3Settings, run_id: str, report: Report) -> None:
    key = key_for(run_id, "for-container.bin")
    expected = payload(run_id, 64 * 1024)

    def internal_get():
        signer = settings.client(settings.internal_endpoint_url)
        url = signer.generate_presigned_url("get_object", Params={"Bucket": settings.bucket, "Key": key}, ExpiresIn=600)
        r = http("GET", url)
        ok = r.status == 200 and r.body == expected
        host = urllib.parse.urlparse(url).netloc
        return ok, f"signed for {host}: status={r.status} bytes={len(r.body)} content_match={r.body == expected}"

    report.check("presigned GET from a second container (internal endpoint)", internal_get)

    def public_url_from_container():
        signer = settings.client(settings.public_endpoint_url)
        url = signer.generate_presigned_url("get_object", Params={"Bucket": settings.bucket, "Key": key}, ExpiresIn=600)
        try:
            r = http("GET", url)
            return False, f"unexpectedly reachable: status={r.status}"
        except urllib.error.URLError as exc:
            return True, f"not reachable from inside a container, as expected ({exc.reason})"

    report.check("public-endpoint URL is unusable inside a container", public_url_from_container, essential=False)


# --------------------------------------------------------------------------- cleanup role


def run_cleanup(settings: S3Settings, run_id: str, report: Report) -> None:
    api = settings.client()

    def cleanup():
        prefix = f"{PREFIX}/{run_id}/"
        keys = [o["Key"] for o in api.list_objects_v2(Bucket=settings.bucket, Prefix=prefix).get("Contents", [])]
        for k in keys:
            api.delete_object(Bucket=settings.bucket, Key=k)
        left = api.list_objects_v2(Bucket=settings.bucket, Prefix=prefix).get("KeyCount", 0)
        return left == 0, f"deleted {len(keys)} objects"

    report.check("cleanup test objects", cleanup, essential=False)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--role", choices=["host", "container", "cleanup"], required=True)
    parser.add_argument("--run-id", default=None)
    args = parser.parse_args()

    run_id = args.run_id or uuid.uuid4().hex[:12]
    settings = S3Settings.from_env()
    report = Report()
    print(f"== S3 compatibility checks · role={args.role} · run_id={run_id}", flush=True)
    {"host": run_host, "container": run_container, "cleanup": run_cleanup}[args.role](settings, run_id, report)
    failed = [r for r in report.rows if r[0] == "FAIL"]
    print(f"== role={args.role}: {len(report.rows) - len(failed)}/{len(report.rows)} checks without failure", flush=True)
    return 1 if report.failed else 0


if __name__ == "__main__":
    sys.exit(main())
