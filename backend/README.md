# backend/

**Owner:** Application workstream (Anika) · **Status:** Phase 1.1 Task 03. Application skeleton plus database roles, the identity schema (migration `0001`, in `database/`) and RLS. No auth endpoints, business entities or worker yet.

Python 3.14 + FastAPI modular monolith (D-006). Dependencies are managed with uv and locked in `uv.lock`.

```text
backend/
├── pyproject.toml          dependencies, ruff, mypy, pytest config
├── uv.lock
├── app/
│   ├── __main__.py         `python -m app`: runs uvicorn with the factory
│   ├── main.py             create_app(): settings, logging, middleware, errors, routers, lifespan
│   ├── admin/bootstrap.py  `python -m app.admin.bootstrap`: roles, database privileges, schema core
│   ├── api/health.py       GET /healthz (liveness), GET /readyz (database readiness + role safety)
│   └── core/
│       ├── config.py       Settings (pydantic-settings); the only module that reads the environment
│       ├── db.py           Database: async SQLAlchemy engine + session factory
│       ├── tenancy.py      TenantContext, tenant_session() (transaction-local app.org_id / app.user_id)
│       ├── logging.py      structlog JSON logging (uvicorn and stdlib logs included)
│       ├── request_context.py  X-Request-ID correlation + access log middleware
│       └── errors.py       domain errors + RFC 9457 problem+json handlers
└── tests/
    ├── testdb.py           test-database config, safety guard, recreate + bootstrap
    ├── unit/               config, test-DB guard, app factory, health, Problem Details, logging
    └── integration/        real PostgreSQL 18 test DB: RLS as core_app, migrations, bootstrap, readiness
```

## Run

```bash
# infrastructure first (PostgreSQL 18 + SeaweedFS), from the repo root
docker compose -f infrastructure/docker-compose.yml up -d postgres s3

cd backend
uv sync
uv run python -m app.admin.bootstrap      # as the Compose superuser: roles + schema core (never rotates passwords;
                                          #   use --rotate-passwords deliberately)
uv run alembic -c ../database/alembic.ini upgrade head   # as core_migrator
uv run python -m app                      # http://127.0.0.1:8000, as core_app
# or, with auto-reload:
uv run uvicorn --factory app.main:create_app --reload
```

| URL | Purpose |
|---|---|
| `GET /healthz` | Liveness. Never touches the database |
| `GET /readyz` | `200` when PostgreSQL answers through a restricted role; `503` problem+json when it is not configured (`database_not_configured`), not reachable (`database_unavailable`), or the role is a superuser, has BYPASSRLS or owns the tables (`database_role_unsafe`) |
| `/api/v1/auth/*` | CSRF token, login, logout, current user, invitation acceptance (D-023) |
| `/api/v1/orgs/{org_id}/…` | Organisation, members, invitations (permission-checked) |
| `/api/v1/docs`, `/api/v1/openapi.json` | API docs and schema |

Public self-registration (`POST /api/v1/auth/register`) is gated by `PUBLIC_REGISTRATION_ENABLED` (default `false`; `D-047`) and creates a new organisation; joining existing organisations remains invitation-only. To create an organisation and invite its first admin via CLI (as `core_app`; the invitation link is printed, the token is not stored):

```bash
uv run python -m app.admin.create_organization --name "Demo Recovery" --slug demo-recovery \
  --kind recovery_facility --admin-email admin@example.test --admin-name "Demo Admin"
```

Locally, e-mails (invitations) are printed to the console, marked as not delivered; hosted environments have no e-mail backend yet, so invitations answer `503 email_unavailable` there.

## Configuration

Settings are environment variables (see `app/core/config.py`). For `APP_ENV=local` (the default) and `test`, the backend also reads `infrastructure/.env`, so every password lives in one file only. `staging` and `production` ignore that file and refuse to start without a database.

| Identity | Used by | Configured by |
|---|---|---|
| `core_app` (no BYPASSRLS, owns nothing) | API, later the worker | `DATABASE_URL`, or `POSTGRES_HOST/PORT/DB` + `CORE_APP_PASSWORD` |
| `core_migrator` (owns schema `core`) | Alembic only | `MIGRATION_DATABASE_URL`, or `POSTGRES_HOST/PORT/DB` + `CORE_MIGRATOR_PASSWORD` |
| PostgreSQL superuser | `app.admin.bootstrap` only | `POSTGRES_USER` + `POSTGRES_PASSWORD` |

`POSTGRES_PASSWORD` alone never configures the API. URLs must use `postgresql+asyncpg`; invalid values are rejected without echoing them.

Other settings: `LOG_LEVEL` (INFO), `LOG_FORMAT` (`json` | `console`), `API_HOST` (127.0.0.1), `API_PORT` (8000), `DB_POOL_SIZE`, `DB_MAX_OVERFLOW`, `DB_POOL_TIMEOUT_S`, `DB_CONNECT_TIMEOUT_S`, `READINESS_TIMEOUT_S`.

Auth settings (defaults in brackets): `SESSION_IDLE_TIMEOUT_S` (43200), `SESSION_ABSOLUTE_TIMEOUT_S` (604800), `SESSION_COOKIE_SECURE` (on except `local`/`test`; must stay on when hosted), `PASSWORD_HASH_TIME_COST` (3), `PASSWORD_HASH_MEMORY_KIB` (65536), `PASSWORD_HASH_PARALLELISM` (4), `LOGIN_WINDOW_S` (900), `LOGIN_MAX_ATTEMPTS_PER_ACCOUNT` (5), `LOGIN_MAX_ATTEMPTS_PER_IP` (50), `INVITATION_TTL_S` (7 days), `PUBLIC_APP_URL` (http://localhost:5173), `EMAIL_BACKEND` (`console` locally, otherwise `disabled`; `console` is refused when hosted).

## Checks (same as CI)

```bash
uv run ruff check . && uv run ruff format --check . && uv run mypy && uv run pytest
```

Integration tests need the Compose PostgreSQL. They run against a dedicated test database (`core_test`, from `CORE_TEST_*` URLs or derived from `infrastructure/.env`) that they drop and recreate each run; a guard fails the run if that could be the development database. Security tests connect as `core_app`. Without PostgreSQL the tests are **skipped** locally, but they **fail** in CI (`CI=true`) or with `CORE_REQUIRE_DB_TESTS=1`. See `docs/04-development/TESTING_STRATEGY.md`.

- Conventions: [`docs/04-development/BACKEND_GUIDELINES.md`](../docs/04-development/BACKEND_GUIDELINES.md)
- Architecture: [`docs/02-architecture/SYSTEM_ARCHITECTURE.md`](../docs/02-architecture/SYSTEM_ARCHITECTURE.md)
