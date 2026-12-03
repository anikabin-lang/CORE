# Backend Guidelines

**Owner:** Application workstream · **Status:** Phase 1.0, revised 2026-12-03 (stack proposed in D-006)

## 1. Stack

Python 3.14 · FastAPI 0.165.x · Pydantic v2 · SQLAlchemy 2.1.x (async, `asyncpg`) · Alembic 1.20.x · boto3 (S3, through one storage module) · httpx (inference client) · Argon2 (`argon2-cffi`) · Pillow + `pillow-heif` (renditions) · structlog · uv (deps and lock file) · ruff (lint and format) · mypy (strict on `app/`) · pytest. PostgreSQL 18.

Versions were checked against the official release pages on 2026-12-03 (D-006). Task 02 confirms that every dependency installs on Python 3.14 on macOS/ARM64 and Windows/AMD64. If one doesn't, the baseline drops to 3.13 and D-006 is updated. Exact versions are pinned in `uv.lock`.

## 2. Layout

```text
backend/
├── pyproject.toml
├── app/
│   ├── main.py              FastAPI app factory, routers, middleware
│   ├── worker.py            job loop entry point (python -m app.worker)
│   ├── seed.py              dev-only seed
│   ├── core/                config (pydantic-settings), db, security, tenancy, errors, logging, storage
│   ├── api/v1/              routers, one per module, thin
│   └── modules/<module>/    models.py · schemas.py · service.py · repository.py · permissions.py
└── tests/
    ├── unit/
    └── integration/
```

Migrations live in `database/migrations/`, and `database/alembic.ini` points `script_location` there and imports `app` metadata.

## 3. Layering rules

- **Routers** parse input, resolve the `TenantContext`, call one service function and return a schema. They contain no SQL and no business rules.
- **Services** hold business rules and transactions, write audit events and call other modules' services. Each service method checks its permission itself (`authorize(ctx, Permission.X)`, which fails closed without a role), even though the router's `require` already did. A side effect that must commit in the same transaction (an inspection starting its survey or load) may call the other module's repository directly.
- **Repositories** run SQL only and take a `TenantContext`. Every query is filtered by `organization_id`. A repository method without tenant scoping is a bug.
- **Tenant transactions.** All tenant database work goes through `core.db.tenant_session(ctx)`. It begins a transaction and sets `app.org_id` (and `app.user_id`) with `set_config(..., true)`, which is transaction-local. RLS then enforces the same scoping in the database (`AUTH_AND_ACCESS_CONTROL.md` §5). No code opens a tenant transaction any other way. The identity module (Task 04) also uses `identity_session` (only `app.user_id`, to resolve memberships before any tenant context), `invitation_token_session` (only `app.invitation_token_hash`, to find one invitation) and `global_session` (global tables only).
- **Database roles.** The API and worker connect as `core_app`. Alembic connects as `core_migrator`. No runtime process ever uses the migrator role.
- **Schemas** (Pydantic) are the API shape. Don't return ORM objects from routers.

## 4. Inference integration

```python
class InferenceClient(Protocol):
    async def infer(self, request: InferenceRequest) -> InferenceResult: ...
    async def models(self) -> list[ModelInfo]: ...

class MockInferenceClient: ...   # deterministic, schema-valid, source="mock"
class HttpInferenceClient: ...   # talks to contracts/inference/v1 over HTTP
```

- The adapter is selected by `INFERENCE_ADAPTER`. Domain code depends only on the protocol.
- `InferenceRequest` and `InferenceResult` Pydantic models are **generated** from `contracts/inference/v1/*.schema.json` (`datamodel-code-generator`), never hand-written.
- The client sends `request_id` = chunk ID, `request_fingerprint` and `attempt_id` = execution ID. It handles both `200` (sync) and `202` followed by `GET /v1/inferences/{request_id}` (`DATA_FLOW.md` §5). The exact service behaviour is **pending Anika's agreement**. Until then, `MockInferenceClient` implements the proposed behaviour exactly, including fingerprint conflicts and replays.
- The worker validates every result against the schema and the declared taxonomy. It writes the raw result and masks under its execution prefix (no transaction open), then normalises the result into `prediction` rows in the finalise transaction.
- Timeouts and whole-request transient errors are retried at the job level (maximum 3 attempts, exponential backoff). Per-item errors are recorded on `model_run_input`.

## 5. Job worker

- **Data model:** `job` (queue) and `job_execution` (attempts), with typed target foreign keys (`DATABASE.md` §4.5). Kinds in Phase 1.1: `inference_chunk`, `media_rendition`, `media_pending_expiry`.
- **Loop:**
  1. Call `core.claim_next_job(worker_id, kinds, lease_seconds)`. This SECURITY DEFINER function returns identifiers only.
  2. Open `tenant_session(org_id)`.
  3. Run the handler. Network and S3 calls happen outside any transaction, with heartbeats that extend the lease.
  4. Finalise in one short transaction that first re-checks the lease token under `FOR UPDATE` (`DATA_FLOW.md` §6).
- **Stale workers.** A worker that loses its lease (heartbeat updates zero rows, or the finalise check fails) stops without writing to the database. Its object-storage writes are confined to its own execution prefix.
- **Idempotent finalisation, never by deletion.** Predictions are inserted with a unique key (`model_run_chunk_id, media_asset_id, result_index`), so a repeated finalisation is a no-op. **No handler updates or deletes a prediction** (D-003, D-016). A user retry is a new model run.
- **No separate scheduler or broker.** Delayed work uses `available_at`. Expired leases are reclaimed by the claim function itself.
- **As built (Task 06, D-025):**
  - `app/modules/jobs/`: `kinds.py` (the controlled `JobKind` list), `errors.py`, `repository.py`, `service.py` (`enqueue`, `claim`, `heartbeat`, `finish`, `fail`, `cancel`). `app/worker/`: `loop.py` (`Worker`), `handlers.py` (registry, empty until Task 07), `__main__.py`.
  - **Enqueue inside the domain transaction:** `await jobs.enqueue(s, ctx.org_id, JobKind.X, media_asset_id=..., max_attempts=settings.job_max_attempts, available_at=...)` with the service's own `tenant_session`. It never commits, so a rolled-back domain change leaves no job. There are no public job endpoints.
  - **A handler** implements `async def run(self, claim) -> Apply | None`. It does its I/O with no transaction open and returns an optional `apply(session)` callback with its domain writes; the worker runs it inside the fenced finishing transaction. It signals failure with `RetryableJobError(code, detail)` or `PermanentJobError(code, detail)`. Codes are short snake_case; details must contain no secrets or personal data. Any other exception (from the handler or from `apply`, e.g. a constraint violation) is retried as `unexpected_error`, keeping only its class name; only a lost database connection during finalisation leaves the job to lease expiry.
  - The worker claims only kinds with a registered handler. Without one (Task 06) it idles and logs `worker.no_handlers`.

## 6. Errors, logging, audit

- Raise domain exceptions (`NotFound`, `PermissionDenied`, `ValidationFailed`, `Conflict`). One handler maps them to `problem+json`.
- Log structured JSON with `request_id`, `org_id`, `user_id`. Never log credentials, session IDs or signed URLs.
- Every create, update and state change in a service writes an `audit_event` in the same transaction.

## 7. Conventions

- Use `async` throughout the request path. CPU-heavy work (thumbnails) runs in the worker.
- Use type hints everywhere. `mypy --strict` must pass for `app/`.
- Use UUIDv7 IDs generated in Python.
- Money isn't used yet. Mass is `Decimal` in kg.
- Configuration comes from `pydantic-settings`. Don't read `os.environ` directly outside `core/config.py`.
- New dependencies need a reason in the commit message. Infrastructure dependencies need a `DECISIONS.md` entry.
