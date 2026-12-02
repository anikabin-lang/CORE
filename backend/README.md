# backend/

**Owner:** Application workstream (Anika) · **Status:** placeholder. Scaffolding starts in Phase 1.

A Python 3.12 + FastAPI modular monolith with two entry points (proposed, D-006):

- `app.main` is the REST API (`/api/v1`).
- `app.worker` is the Postgres-backed job worker (inference jobs, thumbnails, cleanup).

The worker calls the AI inference service only through the `InferenceClient` adapter and the shared contract in [`contracts/inference/`](../contracts/).

- Conventions: [`docs/04-development/BACKEND_GUIDELINES.md`](../docs/04-development/BACKEND_GUIDELINES.md)
- Architecture: [`docs/02-architecture/SYSTEM_ARCHITECTURE.md`](../docs/02-architecture/SYSTEM_ARCHITECTURE.md)
