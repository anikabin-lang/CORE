# API Contracts

**Owner:** Application workstream (§1–3); **shared** with the AI workstream (§4) · **Status:** Phase 1.0 architecture, revised 2026-12-03. §4 is a draft **pending Anika's agreement** (D-020, D-021)

There are two contracts:

1. **Application API**: web client ↔ backend (`/api/v1`). Owned by the application workstream.
2. **Inference contract**: backend worker ↔ inference service (`contracts/inference/v1`). Shared.

The frontend only ever talks to the application API. It never calls the inference service directly.

## 1. Application API conventions

| Topic | Convention |
|---|---|
| Base path | `/api/v1`. Breaking changes go to `/api/v2` |
| Format | JSON, `snake_case` fields |
| IDs | UUID strings |
| Time | ISO 8601 UTC (`2026-12-02T10:15:00Z`) |
| Auth | Session cookie (`AUTH_AND_ACCESS_CONTROL.md`); CSRF header `X-CSRF-Token` on unsafe methods |
| Tenancy | Active organisation in the path: `/api/v1/orgs/{org_id}/…` (explicit, cache-safe, simple to authorise) |
| Pagination | Cursor based: `?limit=50&cursor=…` → `{ "items": [...], "next_cursor": "…" | null }` |
| Filtering | Plain query params (`?project_id=…&status=received`) |
| Errors | RFC 9457 `application/problem+json`: `{type, title, status, detail, errors?: [{field, message}]}` |
| Idempotency | `Idempotency-Key` header **required** on `POST /media/upload-intents` (Task 07) and accepted on `POST /model-runs`. Same key and body: the stored result (signed URLs refreshed); same key, different body: `409 idempotency_key_reused` |
| Decimals | Measured quantities (weights) are JSON strings, e.g. `"8250.000"`, to keep precision (D-024) |
| Foreign ids | An id of another organisation (or an unknown one) is `404` in the path and `422` (`errors[].field`) in a body |
| Schema source | FastAPI OpenAPI at `/api/v1/openapi.json`, from which the TS client is generated |

## 2. Resource map (MVP)

Prefix: `/api/v1/orgs/{org_id}`, except auth and the current user.

| Area | Endpoints |
|---|---|
| Auth (Task 04, A2.1) | `GET /api/v1/auth/csrf` ✅ · `POST /api/v1/auth/register` ✅ (`D-047`, gated by `PUBLIC_REGISTRATION_ENABLED`) · `POST /api/v1/auth/login` ✅ · `POST /api/v1/auth/logout` ✅ · `GET /api/v1/auth/me` ✅ (user + active memberships) · `POST /api/v1/auth/invitations/accept` ✅ |
| Organisation | `GET /` ✅ · `PATCH /` · `GET /members` ✅ · `PATCH/DELETE /members/{membership_id}` ✅ (role change, revoke) · `GET/POST /invitations` ✅ · `POST /invitations/{id}/revoke` ✅ (Task 04; members are added by invitation, D-023) |
| Sites | `GET/POST /sites` ✅ · `GET /sites/{id}` ✅ · `PATCH /sites/{id}` |
| Projects | `GET/POST /projects` ✅ · `GET/PATCH /projects/{id}` ✅ (PATCH: status) |
| Buildings | `GET/POST /projects/{id}/buildings` ✅ · `GET /buildings/{id}` ✅ · `PATCH /buildings/{id}` |
| Surveys | `GET/POST /buildings/{id}/surveys` ✅ · `GET/PATCH /surveys/{id}` ✅ (PATCH: status) |
| Loads | `GET/POST /loads` ✅ (POST may include the first weighbridge ticket) · `GET /loads/{id}` ✅ (with all weighbridge records) · `PATCH /loads/{id}` ✅ (status; origin edits later) · `GET/POST /loads/{id}/weighbridge-records` ✅ |
| Inspections | `POST /surveys/{id}/inspections` ✅ · `POST /loads/{id}/inspections` ✅ · `GET /inspections?survey_id=&load_id=&status=` ✅ · `GET/PATCH /inspections/{id}` ✅ (PATCH: complete or void) |
| Media | `POST /media/upload-intents` ✅ · `POST /media/{id}/complete` ✅ · `POST /media/{id}/abort` ✅ · `GET /media?inspection_id=` or `?load_id=` ✅ · `GET /media/{id}` ✅ (Task 07: signed `download_url`, `preview_url`, `thumbnail_url`) |
| Inference | `POST /model-runs` · `GET /model-runs?inspection_id=` · `GET /model-runs/{id}` · `POST /model-runs/{id}/cancel` · `POST /model-runs/{id}/retry` (new run for failed/cancelled inputs) · `GET /model-runs/{id}/predictions?type=&media_asset_id=` |
| Review | `GET /predictions/{id}` · `POST /predictions/{id}/reviews` · `POST /media/{id}/reviews` (missed object) · `GET /review-queue` |
| Component inventory ✅ (Task 09, D-028) | `GET/POST /surveys/{id}/inventory-items` (`POST` creates a draft from a reviewed detection or manually; `GET` filters `status`, `category`) · `GET/PATCH /inventory-items/{id}` · `POST /inventory-items/{id}/evidence` · `POST /inventory-items/{id}/confirm` · `POST /inventory-items/{id}/withdraw {reason}`. `GET /surveys/{id}/inventory.csv` is later. Errors: `detection_not_reviewed` 422, `evidence_already_linked` 409, `inventory_item_not_draft` 409, `inventory_item_withdrawn` 409, `survey_completed` 409; completing a survey with drafts is `survey_has_draft_inventory` 409 |
| Composition | `GET /loads/{id}/composition` (Phase 2) |
| Passports | Phase 3: `POST /passports` · `GET /passports/{id}` · `POST /passports/{id}/issue` · `GET /passports/{id}/pdf` |
| Audit | `GET /audit-events?entity_type=&entity_id=` |
| Reports | `GET /reports/material-summary?project_id=&from=&to=` |

## 3. AI-related endpoints in detail

### 3.1 Upload inspection media

Implemented in Task 07 (D-026; flow in `FILE_STORAGE_AND_MEDIA.md` §3). Requires `inspection:write`. The owner is an **open** inspection, or a load (documents only).

```http
POST /api/v1/orgs/{org_id}/media/upload-intents
Idempotency-Key: 6f1c…            (required, 1–255 printable characters)
{ "inspection_id": "…",            (or "load_id"; exactly one)
  "files": [{ "filename": "IMG_0012.jpg", "content_type": "image/jpeg", "byte_size": 4821330,
              "kind": "image", "captured_at": null }] }      (kind, captured_at, filename optional)

201 → { "items": [
  { "media_asset_id": "…", "status": "pending", "method": "PUT",
    "upload_url": "http://localhost:8333/…", "headers": { "Content-Type": "image/jpeg", "If-None-Match": "*" },
    "part_size": null, "parts": null, "expires_at": "…", "upload_expires_at": "…" },
  { "media_asset_id": "…", "status": "pending", "method": "multipart",
    "upload_url": null, "headers": {}, "part_size": 16777216,
    "parts": [{ "part_number": 1, "byte_size": 16777216, "upload_url": "…" }, …],
    "expires_at": "…", "upload_expires_at": "…" } ] }
```

- **Single PUT:** send exactly `byte_size` bytes with exactly the returned headers. A `412` means the object is already stored: call `complete`.
- **Multipart:** `PUT` each part, with exactly its `byte_size`, to its URL. No ETags need to be collected.
- `expires_at` is when these URLs stop working. For new URLs, repeat the same request with the same `Idempotency-Key`; it works until `upload_expires_at`, after which `method` is `null`.

```http
POST /api/v1/orgs/{org_id}/media/{id}/complete   { "sha256": "<hex of the whole file>" }
200 → MediaAsset { id, status: "uploaded", kind, sha256, verified_at, processing_status: "queued" | "not_applicable", … }
409 upload_incomplete   (object or parts not all there yet: finish uploading and retry)
409 upload_closed       (expired, cancelled or deleted)
409 checksum_conflict   (already uploaded with a different sha256)
422 upload_rejected     (stored bytes differ from the intent: size, type or checksum; the asset is now "rejected")

POST /api/v1/orgs/{org_id}/media/{id}/abort       → 200 MediaAsset { status: "cancelled" }   (409 upload_closed once uploaded)
GET  /api/v1/orgs/{org_id}/media?inspection_id=…  |  /media/{id}
```

`MediaAsset` fields:

| Fields | Meaning |
|---|---|
| `status` | `pending · uploaded · rejected · expired · cancelled · deleted` |
| `rejection_code` | Why an asset was rejected |
| `processing_status` | `queued · succeeded · failed · not_applicable`, with `processing_error_code` |
| `width`, `height`, `captured_at` | Of the upright original (images) |
| `preview_width`/`_height`, `thumbnail_width`/`_height` | Rendition sizes |
| `download_url`, `preview_url`, `thumbnail_url` | Signed GET URLs, uploaded assets only, `MEDIA_DOWNLOAD_URL_TTL_S` |

Object keys, the bucket and multipart upload ids are never response fields; they appear only inside the short-lived signed URLs (path-style addressing). GPS is never returned. `complete` and `abort` are idempotent. `503 storage_not_configured` or `storage_unavailable` when object storage is missing or failing.

### 3.2 Create an inference job

> **Built in Task 08 against the MOCK adapter (D-027); everything in §3.2–3.5 stays a draft until Anika agrees §4.** Differences from the sketches below: task names are `instance | region | composition` (`incoming_load` accepts `region` and `composition`; `pre_demolition` accepts `instance`); `Idempotency-Key` is required on create and retry; `tasks` and `media_asset_ids` are optional (default: every task of the context, every ready image of the inspection); responses add `progress`, `adapter`, `retry_of_model_run_id`, `cancel_requested_at`, `requested_by`; extra endpoints are `GET /model-runs`, `/model-runs/{id}/inputs`, `POST /model-runs/{id}/cancel` (`409 model_run_finished` for a finished run), `POST /model-runs/{id}/reconcile` (repairs a run whose job ended without updating its chunk; reads never write), `POST /model-runs/{id}/retry` (new run for failed or cancelled inputs, `409` while not final or with nothing to retry), `GET /predictions/{id}`, `GET /predictions/{id}/reviews`, `POST` and `GET /media/{id}/reviews` (added detections). Predictions return `bbox`, `area_fraction`, `polygons`, `mask`, `composition`, `taxonomy`, `model`, `contract_version`, `source`, `review_status` and `current_review`. There is no `GET /loads/{id}/composition` yet.

```http
POST /api/v1/orgs/{org_id}/model-runs
Idempotency-Key: …
{ "inspection_id": "…",
  "media_asset_ids": ["…", "…"],
  "tasks": ["detection", "segmentation", "composition"] }

202 → ModelRun { id, inspection_id, context, status: "queued", tasks, source: "mock" | "live", queued_at }
```

The inspection decides the context (`pre_demolition` or `incoming_load`), and through it the subject (survey or load). Clients do not choose a model. The backend picks the configured default for the context and tasks. The backend splits the run into chunks; clients never see chunks or jobs.

### 3.3 Retrieve status

```http
GET /api/v1/orgs/{org_id}/model-runs/{id}
200 → { id, status: "queued" | "running" | "succeeded" | "partially_succeeded" | "failed" | "cancelled",
        tasks, source, progress: { succeeded: 1, failed: 0, cancelled: 0, pending: 1, total: 2 },
        model: { name, version, taxonomy_version, contract_version },
        error: null | { code, message }, queued_at, started_at, finished_at }
```

The client polls every 2–3 s while the status is `queued` or `running`. Server-sent events can be added later without changing the resource.

### 3.4 Retrieve results (detections, masks, composition)

```http
GET /api/v1/orgs/{org_id}/model-runs/{id}/predictions?media_asset_id=…
200 → { "source": "live" | "mock",
        "taxonomy_version": "v0",
        "items": [
          { "id": "…", "type": "detection", "media_asset_id": "…", "label": "concrete",
            "confidence": 0.91, "bbox": { "x": 0.12, "y": 0.30, "w": 0.25, "h": 0.18 },
            "current_review": null },
          { "id": "…", "type": "segmentation", "media_asset_id": "…", "label": "timber",
            "confidence": 0.84, "area_fraction": 0.07,
            "mask": { "format": "png", "url": "https://…signed…", "width": 4032, "height": 3024 },
            "polygon": [[0.1,0.2],[0.15,0.22], …] | null,
            "current_review": { "decision": "accepted", "reviewer": {…}, "created_at": "…" } },
          { "id": "…", "type": "composition", "media_asset_id": "…",
            "basis": "visible_area_fraction",
            "components": [ { "label": "concrete", "fraction": 0.62, "confidence": 0.8 },
                            { "label": "brick", "fraction": 0.21, "confidence": 0.7 } ] }
        ] }
```

- Coordinates are **normalised 0–1** relative to the upright inference rendition. That rendition has the same aspect ratio as the original after EXIF orientation is applied, so the UI can draw coordinates on the displayed image at any size.
- Masks are served as signed URLs to single-channel PNGs (one per segment), or optionally as polygons for light overlays. The UI draws them on a `<canvas>` with a per-label colour from the taxonomy.
- `GET /loads/{id}/composition` aggregates across media and reports values from both `predicted` and `reviewed` sources so the UI can show both.

### 3.5 Submit human corrections

```http
POST /api/v1/orgs/{org_id}/predictions/{id}/reviews
{ "decision": "accepted" | "corrected" | "rejected",
  "corrected_label": "brick",                        // when corrected
  "corrected_payload": { "bbox": {…} },              // optional geometry fix
  "comment": "…" }
201 → HumanReview
```

## 4. Inference contract (shared): `contracts/inference/v1`

> **Update 2026-12-05 (D-046, Proposed):** schemas, a taxonomy and a first local service now exist in `contracts/inference/v1` as `1.0-draft.2` (optional region confidence, `png_base64` masks). Where they differ from the sketches below, the schema files describe what runs. D-020 and D-021 remain open.
>
> **Status: draft, pending Anika's agreement.** Accepted decision D-004 (the application uses only normalised types defined in `contracts/inference/v1`) is unchanged. How to mark the draft is open (D-021): keep `v1/` with `contract_version: "1.0-draft.N"` (recommended), or introduce `v0/` and amend D-004. No schemas or taxonomies exist yet. The application-side proposals for the items below are recorded here so the mock adapter can implement them. They become the contract only once Anika agrees.

| Topic | Application proposal (pending) |
|---|---|
| Contexts | `pre_demolition_components` and `incoming_load_materials`, declared in `GET /v1/models` |
| Taxonomies | Two, versioned separately (`taxonomy_id` + `taxonomy_version`): components and materials. Labels are stable codes. Anika also owns the content; the code → application category mapping is shared |
| Instances vs regions | Components: instances (box, optional mask). Materials: semantic regions + composition |
| Box / mask | Box `{x, y, w, h}` normalised 0–1, origin top-left. Mask: COCO RLE in transit (PNG and polygon optional). The application stores PNGs |
| Coordinate frame | Pixels of the upright rendition sent (EXIF orientation applied) |
| Rendition | JPEG, sRGB, EXIF/GPS stripped, long edge ≤ N px (N chosen by Anika), HEIC converted; `width`, `height`, `sha256` in the request |
| Request identity | `request_id` = model-run chunk ID; `request_fingerprint`; `attempt_id` for logs only (`DATA_FLOW.md` §5.2) |
| Replay | Idempotent POST; `GET /v1/inferences/{request_id}`; `409` on fingerprint mismatch; ≥ 7-day retention; refreshed signed URLs (`DATA_FLOW.md` §5.3–5.4) |
| Per-media status | Each item in `results[]` has `status: ok | error`, `code`, `retryable`; overall status may be `partially_succeeded` |
| Provenance | Model name, version and weights ID, taxonomy ID and version, preprocessing version, thresholds used |
| Execution | Async-capable from the start (`202` + GET); `200` with the result allowed as a shortcut |

The worker sends an `InferenceRequest` and receives an `InferenceResult`. JSON Schemas live in `contracts/inference/v1/` and are the single source. Pydantic models (backend) and test fixtures are generated from them. **The inference service can use any model architecture as long as it emits this shape.**

### 4.1 Transport

Proposed default: HTTP.

- `POST {INFERENCE_URL}/v1/inferences` with `InferenceRequest` (proposed; earlier draft: `/v1/infer`).
- The service may reply `200` with an `InferenceResult` (sync, short jobs) or `202 {"request_id", "status"}`.
- For async jobs, the worker polls `GET /v1/inferences/{request_id}`. The ID is chosen by the application, so a worker crash never loses it. Polling vs callbacks remains Anika's call; the application proposes polling, because callbacks need an inbound endpoint and their own idempotency.
- `GET /v1/health` and `GET /v1/models` (available models, tasks, taxonomy version).

### 4.2 Request

```json
{
  "contract_version": "1.0-draft.1",
  "request_id": "model_run_chunk uuid",
  "request_fingerprint": "sha256 hex (excludes urls)",
  "attempt_id": "job_execution uuid (logs only)",
  "context": "incoming_load_materials",
  "tasks": ["detection", "segmentation", "composition"],
  "media": [
    { "media_id": "uuid", "url": "signed GET url (refreshed per attempt)", "url_expires_at": "…",
      "content_type": "image/jpeg", "width": 2048, "height": 1536, "sha256": "…" }
  ],
  "options": { "model": null, "min_confidence": 0.25 }
}
```

### 4.3 Result

```json
{
  "contract_version": "1.0",
  "request_id": "…",
  "status": "succeeded",
  "model": { "name": "string", "version": "string", "taxonomy_version": "v0" },
  "results": [
    {
      "media_id": "uuid",
      "detections": [ { "label": "concrete", "confidence": 0.91,
                        "bbox": { "x": 0.12, "y": 0.30, "w": 0.25, "h": 0.18 } } ],
      "segments": [ { "label": "timber", "confidence": 0.84, "area_fraction": 0.07,
                      "mask": { "encoding": "rle_coco" | "png_base64" | "polygon", "data": "…" } } ],
      "composition": { "basis": "visible_area_fraction",
                       "components": [ { "label": "concrete", "fraction": 0.62, "confidence": 0.8 } ] },
      "errors": []
    }
  ],
  "timing_ms": 1840
}
```

The worker turns each detection or segment into a `Prediction` row. It decodes masks to PNGs and stores them and the full raw result under the execution prefix (`FILE_STORAGE_AND_MEDIA.md` §2; key on `model_run_chunk.raw_result_key`). It rejects labels that aren't in the declared taxonomy version.

### 4.4 Versioning rules

- `contract_version` is `MAJOR.MINOR`. Minor versions may add optional fields; major versions break. While the contract is a draft (D-021, pending), breaking changes inside `v1/` would be marked by the `-draft.N` suffix.
- The taxonomy is versioned separately (`taxonomy_version`) and owned by the AI workstream. The application stores labels as strings and loads display names and colours from the taxonomy file.
- Changing either needs a schema update in `contracts/` and a `DECISIONS.md` entry.

### 4.5 Mock adapter

`MockInferenceClient` returns deterministic, schema-valid results seeded by `media_id`, with `model.name = "mock"`. The run is stored with `source = "mock"`. The frontend shows a **MOCK DATA** badge on any run or prediction where `source == "mock"`. Mock fixtures live in `contracts/inference/v1/examples/` so the backend mock, the frontend MSW handlers and the AI-side contract tests all use the same examples.
