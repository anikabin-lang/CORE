# API Contracts

**Owner:** Application workstream (§1–3); **shared** with the AI workstream (§4) · **Status:** Phase 0B design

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
| Idempotency | `Idempotency-Key` header accepted on `POST /model-runs` and `POST /media/upload-intents` |
| Schema source | FastAPI OpenAPI at `/api/v1/openapi.json`, from which the TS client is generated |

## 2. Resource map (MVP)

Prefix: `/api/v1/orgs/{org_id}`, except auth and the current user.

| Area | Endpoints |
|---|---|
| Auth | `POST /api/v1/auth/login`, `POST /api/v1/auth/logout`, `GET /api/v1/me` (user + memberships) |
| Organisation | `GET /` · `PATCH /` · `GET/POST /members` · `PATCH/DELETE /members/{membership_id}` |
| Sites | `GET/POST /sites` · `GET/PATCH /sites/{id}` |
| Projects | `GET/POST /projects` · `GET/PATCH /projects/{id}` |
| Surveys | `GET/POST /projects/{id}/surveys` · `GET/PATCH /surveys/{id}` |
| Loads | `GET/POST /loads` · `GET/PATCH /loads/{id}` · `POST /loads/{id}/weighbridge-records` |
| Media | `POST /media/upload-intents` · `POST /media/{id}/complete` · `GET /media?subject_type=&subject_id=` · `GET /media/{id}` (includes short-lived `download_url`, `thumbnail_url`) |
| Inference | `POST /model-runs` · `GET /model-runs?subject_type=&subject_id=` · `GET /model-runs/{id}` · `POST /model-runs/{id}/cancel` · `GET /model-runs/{id}/predictions?type=&media_asset_id=` |
| Review | `GET /predictions/{id}` · `POST /predictions/{id}/reviews` · `POST /media/{id}/reviews` (missed object) · `GET /review-queue` |
| Composition | `GET /loads/{id}/composition` · `GET /projects/{id}/composition` |
| Passports | `POST /passports` · `GET /passports/{id}` · `POST /passports/{id}/issue` · `GET /passports/{id}/pdf` |
| Audit | `GET /audit-events?entity_type=&entity_id=` |
| Reports | `GET /reports/material-summary?project_id=&from=&to=` |

## 3. AI-related endpoints in detail

### 3.1 Upload inspection media

```http
POST /api/v1/orgs/{org_id}/media/upload-intents
{ "subject_type": "incoming_load", "subject_id": "…",
  "files": [{ "filename": "IMG_0012.jpg", "content_type": "image/jpeg", "byte_size": 4821330 }] }

201 → { "items": [{ "media_asset_id": "…", "upload_url": "https://…", "method": "PUT",
                     "headers": { "Content-Type": "image/jpeg" }, "expires_at": "…" }] }
```

The browser sends a `PUT` to `upload_url`, then:

```http
POST /api/v1/orgs/{org_id}/media/{id}/complete   { "sha256": "…" }
200 → MediaAsset { id, status: "uploaded", kind, width, height, thumbnail_url, … }
```

### 3.2 Create an inference job

```http
POST /api/v1/orgs/{org_id}/model-runs
{ "media_asset_ids": ["…", "…"],
  "tasks": ["detection", "segmentation", "composition"],
  "subject": { "type": "incoming_load", "id": "…" } }

202 → ModelRun { id, status: "queued", tasks, source: "mock" | "live", queued_at }
```

`subject` links the run, and therefore all its predictions, to a project or load record. Clients do not choose a model. The backend picks the configured default for the requested tasks.

### 3.3 Retrieve status

```http
GET /api/v1/orgs/{org_id}/model-runs/{id}
200 → { id, status, tasks, source, progress: { completed_media: 1, total_media: 2 },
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

- Coordinates are **normalised 0–1** relative to the original media dimensions, so the UI can draw them at any display size.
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

The worker sends an `InferenceRequest` and receives an `InferenceResult`. JSON Schemas live in `contracts/inference/v1/` and are the single source. Pydantic models (backend) and test fixtures are generated from them. **The inference service can use any model architecture as long as it emits this shape.**

### 4.1 Transport

Proposed default: HTTP.

- `POST {INFERENCE_URL}/v1/infer` with `InferenceRequest`.
- The service may reply `200` with an `InferenceResult` (sync, short jobs) or `202 {"inference_id"}`.
- For async jobs, the worker polls `GET /v1/infer/{inference_id}`, or the service POSTs the result to a callback URL. Whether to use polling or callbacks is still open; the AI workstream decides.
- `GET /v1/health` and `GET /v1/models` (available models, tasks, taxonomy version).

### 4.2 Request

```json
{
  "contract_version": "1.0",
  "request_id": "model_run uuid",
  "tasks": ["detection", "segmentation", "composition"],
  "media": [
    { "media_id": "uuid", "url": "signed GET url", "content_type": "image/jpeg",
      "width": 4032, "height": 3024 }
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

The worker turns each detection or segment into a `Prediction` row. It decodes masks to PNGs in object storage, stores the full raw result at `model_run.raw_result_key`, and rejects labels that aren't in the declared taxonomy version.

### 4.4 Versioning rules

- `contract_version` is `MAJOR.MINOR`. Minor versions may add optional fields; major versions break.
- The taxonomy is versioned separately (`taxonomy_version`) and owned by the AI workstream. The application stores labels as strings and loads display names and colours from the taxonomy file.
- Changing either needs a schema update in `contracts/` and a `DECISIONS.md` entry.

### 4.5 Mock adapter

`MockInferenceClient` returns deterministic, schema-valid results seeded by `media_id`, with `model.name = "mock"`. The run is stored with `source = "mock"`. The frontend shows a **MOCK DATA** badge on any run or prediction where `source == "mock"`. Mock fixtures live in `contracts/inference/v1/examples/` so the backend mock, the frontend MSW handlers and the AI-side contract tests all use the same examples.
