# System Architecture

**Owner:** Application workstream · **Status:** Phase 1.0 architecture, revised 2026-12-03 (proposed; see D-006 to D-022)

## 1. Goals

- **Active MVP (`D-048`):** Focus exclusively on **after-demolition / post-demolition** (`incoming_load`) material identification, segmentation, human verification, and recovery tracking via `inspection` → media (photos & MP4/MOV video) → AI (`core-seg-e2-seed123-repro v1.0`) → human review (`D-015`). Before-demolition (`pre_demolition`) creation and inference are disabled (`HTTP 422`) and deferred to Phase 4+, while historical schema/records stay preserved (`D-048`).
- Record the incoming-load material chain through to passport (`Phase 3`), with full provenance.
- Treat AI inspection as a replaceable service behind a stable contract (`contracts/inference/v1/`).
- Keep the MVP small enough for two people to run locally on a laptop.

## 2. Component overview

```mermaid
flowchart LR
    subgraph Client
        FE[Web client<br/>React + TS SPA]
    end
    subgraph Application["Application (Anika)"]
        API[API service<br/>FastAPI]
        WK[Job worker<br/>same codebase]
        DB[(PostgreSQL)]
    end
    OBJ[(Object storage<br/>S3-compatible; SeaweedFS locally)]
    subgraph AI["AI (Anika)"]
        INF[Inference service<br/>contracts/inference/v1]
    end

    FE -- "REST /api/v1 (session cookie)" --> API
    FE -- "presigned PUT/GET" --> OBJ
    API --> DB
    API -- "presign" --> OBJ
    WK --> DB
    WK -- "InferenceRequest" --> INF
    INF -- "read media via signed URL" --> OBJ
    INF -- "InferenceResult (sync or callback)" --> WK
    WK -- "store masks" --> OBJ
```

| Component | Responsibility | Owner |
|---|---|---|
| Web client | UI, forms, upload, inspection viewer, review, reports | Application |
| API service | Auth, tenancy, domain CRUD, validation, presigning, audit, OpenAPI | Application |
| Job worker | Claims jobs (inference chunks, media renditions, expiry) through `core.claim_next_job`, calls the inference adapter, normalises and persists predictions. **Task 06:** the loop, leases, heartbeats, fencing, retries and graceful shutdown exist (`uv run python -m app.worker`, as `core_app`); **Task 07:** media expiry and rendition handlers; **Task 08:** the inference chunk handler with the **mock** adapter, fenced finalisation of predictions and masks (D-027) | Application |
| PostgreSQL | System of record | Application |
| Object storage | Original media, thumbnails, mask images, exports | Application (bucket layout); AI reads |
| Inference service | Runs models and returns contract-shaped results | AI |
| `contracts/inference/` | JSON Schemas shared by worker and inference service | Shared |

## 3. Backend internal structure (modular monolith)

One deployable backend, organised by domain module. The API and the worker are two entry points into the same package.

```text
backend/app/
├── api/            HTTP routers; translate HTTP <-> service calls only
├── core/           config, db session, security, tenancy context, errors
├── modules/
│   ├── identity/       Organization, User, Membership, sessions, idempotency keys
│   ├── places/         Site, Project, Building
│   ├── surveys/        PreDemolitionSurvey, ComponentInventoryItem, ComponentEvidence
│   ├── loads/          IncomingLoad (incl. origin), WeighbridgeRecord
│   ├── media/          MediaAsset, presigning, renditions, thumbnails
│   ├── inspection/     Inspection, ModelRun/Input/Chunk, Prediction, HumanReview, inference adapters
│   ├── jobs/           Job, JobExecution, claim/lease/heartbeat
│   ├── audit/          AuditEvent
│   └── passports/      MaterialPassport (Phase 3)
└── worker/         job loop and handlers
```

Each module has `models.py` (SQLAlchemy), `schemas.py` (Pydantic), `service.py` (business rules) and `repository.py` (queries, always org-scoped). Modules import each other only through `service.py`.

Later modules (Phase 4+) slot in the same way: `processing/`, `quality/`, `dispatch/`.

## 4. Key architectural choices

| Concern | Choice | Why |
|---|---|---|
| Shape | Modular monolith + worker | Two-person team, so one deployable unit is simpler |
| Inference coupling | Adapter interface (`InferenceClient`) with `MockInferenceClient` and `HttpInferenceClient` | Frontend and domain code never see model specifics |
| Async work | Postgres-backed queue: `job` + `job_execution`, typed targets, SECURITY DEFINER claim owned by a NOLOGIN role with narrow RLS policies, execution id as fencing token (D-010, D-025) | No Redis or broker; inference is minutes-scale, not high throughput |
| Media transfer | Presigned URLs (D-009) | Keeps large files off the API |
| Tenancy | `organization_id` on all tenant rows, composite tenant FKs, forced RLS with transaction-local context (D-011) | Defence in depth that is cheap to add now and hard to retrofit later |
| Domain spine | `inspection` joins surveys and loads to media, AI and review (D-015) | One pipeline for both workflows |
| API typing | OpenAPI generated by FastAPI, which generates the TS client | One source of truth for types |
| Immutability | Predictions, reviews, weighbridge records and audit events are append-only; retries create new runs (D-003, D-016) | Traceability, model evaluation |

## 5. Non-functional targets (MVP)

- **Media:** images up to 25 MB and videos up to 500 MB per file (configurable).
- **Inference latency:** asynchronous. The UI polls job status and makes no synchronous promise.
- **Availability:** single-region, best effort. Nightly database backups once hosted.
- **Security:** HTTPS everywhere outside local, httpOnly session cookies, org-scoped authorisation, private buckets, short-lived signed URLs.
- **Observability:** structured JSON logs with request ID and org ID, and a `/healthz` endpoint per service.

## 6. Related documents

[`DATA_FLOW.md`](DATA_FLOW.md) · [`DATABASE.md`](DATABASE.md) · [`API_CONTRACTS.md`](API_CONTRACTS.md) · [`AUTH_AND_ACCESS_CONTROL.md`](AUTH_AND_ACCESS_CONTROL.md) · [`FILE_STORAGE_AND_MEDIA.md`](FILE_STORAGE_AND_MEDIA.md) · [`DEPLOYMENT.md`](DEPLOYMENT.md)
