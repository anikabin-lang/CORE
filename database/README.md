# database/

**Owner:** Application workstream (Anika) · **Status:** Phase 1.1 Task 03. Migration `0001`: identity tables, audit, idempotency and tenant RLS.

| Path | Contents |
|---|---|
| `alembic.ini` | Alembic configuration. Holds no URL: `env.py` takes it from the backend settings. |
| `migrations/env.py` | Async (asyncpg). Connects as `core_migrator` only and refuses a superuser or `core_app`. Version table: `core.alembic_version`. |
| `migrations/versions/` | Hand-written SQL migrations. Never edit an applied migration. |
| `seeds/` | Development-only seed data (later task). |

Run from `backend/` (after `uv run python -m app.admin.bootstrap`, which creates the roles and schema `core`):

```bash
uv run alembic -c ../database/alembic.ini upgrade head
uv run alembic -c ../database/alembic.ini current
uv run alembic -c ../database/alembic.ini downgrade -1
```

The migration URL is `MIGRATION_DATABASE_URL`, or `POSTGRES_HOST/PORT/DB` with `CORE_MIGRATOR_PASSWORD` (read from `infrastructure/.env` locally). Downgrades remove what a revision created; they never drop roles or the `core` schema, which belong to the bootstrap.

Schema design: [`docs/02-architecture/DATABASE.md`](../docs/02-architecture/DATABASE.md). Roles and policies: [`AUTH_AND_ACCESS_CONTROL.md`](../docs/02-architecture/AUTH_AND_ACCESS_CONTROL.md) §5.
