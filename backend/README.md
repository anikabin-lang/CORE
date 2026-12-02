# backend/

**Owner:** Application workstream (Anika) · **Status:** Phase 1.1 Task 02. Application skeleton only: no domain models, migrations, auth or worker yet.

Python 3.14 + FastAPI modular monolith (D-006). Dependencies are managed with uv and locked in `uv.lock`.

```text
backend/
├── pyproject.toml          dependencies, ruff, mypy, pytest config
├── uv.lock
├── app/
│   ├── __main__.py         `python -m app`: runs uvicorn with the factory
│   ├── main.py             create_app(): settings, logging, middleware, errors, routers, lifespan
│   ├── api/health.py       GET /healthz (liveness), GET /readyz (database readiness)
│   └── core/
│       ├── config.py       Settings (pydantic-settings); the only module that reads the environment
│       ├── db.py           Database: async SQLAlchemy engine + session factory
│       ├── tenancy.py      TenantContext, tenant_session() (transaction-local app.org_id / app.user_id)
│       ├── logging.py      structlog JSON logging (uvicorn and stdlib logs included)
│       ├── request_context.py  X-Request-ID correlation + access log middleware
│       └── errors.py       domain errors + RFC 9457 problem+json handlers
└── tests/
    ├── unit/               config, app factory, health, Problem Details, request IDs, logging
    └── integration/        real PostgreSQL 18: version, tenant_session isolation, readiness
```

## Run

```bash
# infrastructure first (PostgreSQL 18 + SeaweedFS), from the repo root
docker compose -f infrastructure/docker-compose.yml up -d postgres s3

cd backend
uv sync
uv run python -m app                      # http://127.0.0.1:8000
# or, with auto-reload:
uv run uvicorn --factory app.main:create_app --reload
```

| URL | Purpose |
|---|---|
| `GET /healthz` | Liveness. Never touches the database |
| `GET /readyz` | `200` when PostgreSQL answers `SELECT 1`; `503` problem+json when it is not configured or not reachable |
| `/api/v1/docs`, `/api/v1/openapi.json` | API docs and schema |

## Configuration

Settings are environment variables (see `app/core/config.py`). For `APP_ENV=local` (the default) and `test`, the backend also reads `infrastructure/.env`. It builds the database URL from `POSTGRES_HOST` (default `localhost`), `POSTGRES_PORT`, `POSTGRES_DB`, `POSTGRES_USER` and `POSTGRES_PASSWORD`, so the password lives in one file only. An explicit `DATABASE_URL` (`postgresql+asyncpg://…`) overrides them. `staging` and `production` ignore `infrastructure/.env` and refuse to start without a database.

Other settings: `LOG_LEVEL` (INFO), `LOG_FORMAT` (`json` | `console`), `API_HOST` (127.0.0.1), `API_PORT` (8000), `DB_POOL_SIZE`, `DB_MAX_OVERFLOW`, `DB_POOL_TIMEOUT_S`, `DB_CONNECT_TIMEOUT_S`, `READINESS_TIMEOUT_S`.

Until Task 03 creates the `core_app` and `core_migrator` roles, the backend connects as the Compose `core` user, which is a superuser and therefore bypasses RLS.

## Checks (same as CI)

```bash
uv run ruff check . && uv run ruff format --check . && uv run mypy && uv run pytest
```

Integration tests need the Compose PostgreSQL. Without it they are **skipped** locally, but they **fail** in CI (`CI=true`) or with `CORE_REQUIRE_DB_TESTS=1`.

- Conventions: [`docs/04-development/BACKEND_GUIDELINES.md`](../docs/04-development/BACKEND_GUIDELINES.md)
- Architecture: [`docs/02-architecture/SYSTEM_ARCHITECTURE.md`](../docs/02-architecture/SYSTEM_ARCHITECTURE.md)
