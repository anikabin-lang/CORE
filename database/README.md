# database/

**Owner:** Application workstream (Anika) · **Status:** placeholder

| Path | Contents |
|---|---|
| `migrations/` | Alembic migrations (Phase 1 baseline). Never edit an applied migration. |
| `seeds/` | Development-only seed data (demo organisation, users per role, mock runs). |
| `alembic.ini` | Phase 1. `script_location = migrations`, uses `backend/app` metadata. |

Schema design: [`docs/02-architecture/DATABASE.md`](../docs/02-architecture/DATABASE.md)
