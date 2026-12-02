# Backend Guidelines

**Owner:** Application workstream · **Status:** Phase 0B (stack proposed in D-006)

## 1. Stack

Python 3.12 · FastAPI · Pydantic v2 · SQLAlchemy 2.x (async, `asyncpg`) · Alembic · boto3 / aioboto3 (S3) · httpx (inference client) · Argon2 (`argon2-cffi`) · structlog · uv (deps) · ruff (lint and format) · mypy (strict on `app/`) · pytest.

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
- **Services** hold business rules and transactions, write audit events and call other modules' services.
- **Repositories** run SQL only and take a `TenantContext`. Every query is filtered by `organization_id`. A repository method without tenant scoping is a review blocker.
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
- The worker validates every result against the schema and the declared taxonomy, stores the raw result, then normalises it into `prediction` rows in one transaction.
- Timeouts, retries (maximum 3, exponential backoff) and errors are recorded on `model_run`.

## 5. Job worker

- One loop: claim the oldest `queued` job with `FOR UPDATE SKIP LOCKED`, set `running` with a lease, run the handler, then commit the result.
- Handlers are idempotent. A retried job deletes or ignores partial predictions from the previous attempt (writes are keyed by `model_run_id`).
- Job types (MVP): `model_run`, `thumbnail`, `pending_media_cleanup`. A small `job` table may generalise this if more types appear.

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
