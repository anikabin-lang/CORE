# File Storage and Media

**Owner:** Application workstream · **Status:** Phase 1.1 Task 07 implemented, 2026-12-03 (D-009, D-026 proposed)

## 1. Storage backend

- **S3-compatible object storage, accessed only through the S3 API.** Every setting comes from `S3_*` variables (`infrastructure/.env.example`), so the implementation can be replaced without changing application code.
- **Local:** SeaweedFS (`chrislusf/seaweedfs:4.56`) in Docker Compose, under the service name `s3`. It is the proposed default (D-009), and it passed the compatibility checks in `infrastructure/scripts/check-local-env.sh` on macOS/ARM64. A native Windows/AMD64 run by Anika is still pending. **Garage** is the fallback if a check fails there.
- **MinIO is no longer the default.** Its community repository was archived on 2026-04-25, and the community edition is now distributed as source only.
- **Hosted:** a managed S3-compatible service, in an Indian region if data residency requires it (open question in `CONTEXT.md`). The provider choice is in `DEPLOYMENT.md`.
- One private bucket per environment (`core-local`, `core-staging`, `core-prod`). There is no public bucket access.
- The database stores metadata (`media_asset`) and the object key, never file bytes.

## 2. Key layout

```text
orgs/{org_id}/media/{media_asset_id}/original.{ext}
orgs/{org_id}/media/{media_asset_id}/renditions/{execution_id}/preview.jpg    # display + inference rendition (§5)
orgs/{org_id}/media/{media_asset_id}/renditions/{execution_id}/thumbnail.jpg
orgs/{org_id}/model-runs/{run_id}/chunks/{chunk_id}/executions/{execution_id}/raw_result.json
orgs/{org_id}/model-runs/{run_id}/chunks/{chunk_id}/executions/{execution_id}/masks/{media_asset_id}/{result_index}.png
orgs/{org_id}/passports/{passport_id}/v{version}.pdf
exports/training/{export_id}/manifest.jsonl          # Phase 2, see DATA_FLOW.md §4
```

Object keys never contain user-supplied filenames. The original filename is kept in `media_asset` metadata only. The server generates every key; clients never send a key or a bucket name.

Renditions follow the same rule as model-run outputs below: each `media_rendition` execution writes under its own `execution_id`, and only the fenced apply records which keys are authoritative.

Model-run outputs are written under the **execution** (attempt) that produced them. A stale worker whose lease has expired can therefore never overwrite the output of the execution that finalised the chunk. The authoritative keys are the ones referenced by `model_run_chunk.finalized_execution_id` and the prediction payloads (`DATA_FLOW.md` §5.5). Prefixes of executions that never finalised are cleaned up later.

## 3. Upload flow

Implemented in Task 07 (D-026). Endpoints: `API_CONTRACTS.md` §3.1.

1. **Intent.** The client asks for upload intents with an `Idempotency-Key`, for an **open inspection**, or for documents of a **load** (one owner per asset, D-024). The API checks membership, the `inspection:write` permission, the owner, each file's kind, type and size, and the per-request file limit. In **one transaction** it then:
   - creates `media_asset(status=pending, upload_expires_at=now()+MEDIA_UPLOAD_WINDOW_S)`;
   - enqueues `job(kind=media_pending_expiry, available_at=upload_expires_at)`;
   - writes the audit event and the idempotency record.

   It returns upload instructions signed with the **public** endpoint. A URL lives `MEDIA_UPLOAD_URL_TTL_S` (15 min), or less if the window closes sooner. Repeating the request with the same key returns the same assets with freshly signed URLs; nothing is duplicated.
2. **Upload.** The browser uploads directly to storage; originals are never altered.
   - **Single PUT** (up to `MEDIA_MULTIPART_THRESHOLD_BYTES`, 16 MB): send exactly the returned headers: `Content-Type`, and `If-None-Match: *`. `Content-Length` is signed too. A `412` means the object is already stored: call `complete`.
   - **Multipart** (above 16 MB): the server creates the upload and returns one signed URL per part, each with its exact length (`MEDIA_MULTIPART_PART_BYTES`, 16 MB parts). The client never sends ETags; the server lists and completes the parts itself.
3. **Complete.** The client sends the SHA-256 it computed. With **no transaction open**, the API:
   - for multipart: checks that the listed parts match the plan exactly, then completes the upload (`If-None-Match: *`);
   - reads the object once, streaming, to compute its SHA-256 and size and to sniff its type from the magic bytes. Multipart ETags are not checksums, so they are never used.

   It then locks the row. If the asset is still `pending`, it records `uploaded` (`verified_at`, `sha256`), or `rejected` with a code, and audits the result. For an image, it also enqueues `media_rendition` in the same transaction. Completion is idempotent: a repeat returns the current state. It never accepts an asset that has expired.
4. **Abort.** `POST /media/{id}/abort` makes a pending asset `cancelled` and removes its objects on a best-effort basis.
5. **Expiry.** `media_pending_expiry` runs when the window closes:
   - a still-`pending` asset becomes `expired`;
   - for `expired`, `rejected` and `cancelled` assets, it aborts unfinished multipart uploads, deletes the original (a missing object is fine) and sets `objects_removed_at`;
   - an `uploaded` asset is never touched.

   Storage errors retry with backoff. There is no bucket-wide sweeper.

## 4. Accepted media (MVP)

| Kind | Types | Max size (default) |
|---|---|---|
| Image | `image/jpeg`, `image/png`, `image/heic` (converted to JPEG for display and inference), `image/webp` | 25 MB |
| Video | `video/mp4`, `video/quicktime` | 500 MB |
| Document | `application/pdf` (lab certificates, delivery notes, later) | 25 MB |

Video inference (frame sampling) is an AI-workstream decision. Video is stored in MVP but initially only shown, not inferred, unless the inference service declares video support in `/v1/models`.

## 5. Derived files

- **Preview (the display and inference rendition)**, generated by the `media_rendition` job (Pillow + `pillow-heif`, D-026):
  - a JPEG in sRGB (ICC profiles converted; transparency flattened on white);
  - EXIF orientation applied, so the pixels are upright;
  - **all metadata, including GPS, removed**;
  - long edge capped at `MEDIA_PREVIEW_MAX_PX` (2048; the inference value, `INFERENCE_RENDITION_MAX_PX`, is still to be agreed with Anika);
  - HEIC converted (if `MEDIA_HEIC_ENABLED`).

  Its key, SHA-256, width and height are stored in the `rendition_*` columns of `media_asset`. This rendition will be the **only** image sent to the inference service, and its pixels will define the coordinate frame of all AI output (proposal pending Anika, `API_CONTRACTS.md` §4).
- **Thumbnail:** a JPEG capped at `MEDIA_THUMBNAIL_MAX_PX` (512) from the same job, with the same processing. Both files are written under the execution's prefix. The job checks the original's SHA-256 again before decoding it.
- **Processing status:** `queued`, then `succeeded`. An image that cannot be decoded, or is too large, gets `failed` with a code and is not retried. Documents and videos get `not_applicable`; video processing is not implemented. Storage errors retry; when the attempts run out, reads report `failed`.
- **Masks:** stored by the worker as single-channel PNGs in rendition dimensions, under the execution prefix. The key is in the prediction payload. The UI uses a signed URL as a canvas overlay.
- Renditions, thumbnails and masks are **not** separate `media_asset` rows.

## 6. Access

- Downloads always use **short-lived signed GET URLs** (default 10 minutes), issued after the access checks in `AUTH_AND_ACCESS_CONTROL.md` §5.
- **Two signing endpoints.** Signatures are bound to the host name; the compatibility checks confirm that rewriting the host gives `403`. So:
  - URLs for the **browser** are signed with `S3_PUBLIC_ENDPOINT_URL` (locally `http://localhost:8333`);
  - URLs for **other containers**, such as the inference service, are signed with `S3_INTERNAL_ENDPOINT_URL` (locally `http://s3:8333`).
- The inference service gets signed GET URLs for renditions only. They are freshly signed for each attempt, with a lifetime of `INFERENCE_MEDIA_URL_TTL_S` (`DATA_FLOW.md` §5.3).
- Path-style addressing (`http://host/bucket/key`) is used everywhere (`S3_ADDRESSING_STYLE=path`).
- Bucket CORS is applied by `infrastructure/s3/init_bucket.py`:
  - allowed origins from `S3_CORS_ALLOWED_ORIGINS`;
  - methods `GET`, `PUT` and `HEAD`;
  - all request headers allowed;
  - `ETag` exposed, which browsers need to complete multipart uploads.

## 7. Metadata, privacy and retention

- EXIF is read by the rendition job for `captured_at` (only when it carries a time-zone offset), dimensions and GPS. GPS is stored only if the organisation setting `store_gps` is true. **The default is false**, pending a product decision (`CONTEXT.md`).
- Site photos may contain people and vehicle registrations, which are personal data under India's DPDP Act. The MVP does not blur them automatically. Access is limited to members of the owning organisation. Automatic blurring is a later requirement, pending legal guidance.
- The obligations of the DPDP Act and Rules (phased commencement) are product and legal questions, to be validated with counsel. Adding these controls does **not** make CORE compliant (`CONTEXT.md`).
- Retention: keep media for the organisation's lifetime by default. Deleting an asset marks the row `deleted` and removes objects asynchronously. Assets referenced by an **issued** passport cannot be deleted.
- Only media from organisations with `settings.allow_training_export = true` is included in training exports.

## 8. Integrity

- `sha256` is computed from the stored object when the upload completes and must equal the client's hash; a trigger makes it immutable afterwards. Duplicate uploads of the same hash within a subject will trigger a warning in the UI and are not blocked (not implemented yet).
- Originals are write-once (`If-None-Match: *` on PUT and on multipart completion).
- Object versioning is enabled in hosted buckets to protect against accidental overwrite or delete.
