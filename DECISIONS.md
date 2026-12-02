# Decision Log

Newest decisions go at the bottom. **Accepted** entries describe current practice. **Proposed** entries are the working default: either workstream can revise one by updating its entry, with no separate approval step.

Format: `D-NNN — Title` · status · owner · date, then context, decision and consequences.

---

### D-001 — Monorepo with workstream-owned directories
**Accepted** · shared · 2026-12-02
One repository holds both workstreams. Top-level directories map to owners (see `TEAM_WORKSTREAMS.md`). This keeps the inference contract and the application in one place and avoids cross-repo version drift.

### D-002 — Trunk-based work on `main`
**Accepted** · shared · 2026-12-02
Both contributors commit and push directly to `main`. There are no feature branches or required approvals. Shared changes are flagged in commit messages.

### D-003 — Human review never overwrites predictions
**Accepted** · shared · 2026-12-02
A `Prediction` cannot be changed after it is written. A `HumanReview` is a separate record that references it and holds the decision and any corrected payload. This keeps model evaluation honest and produces training feedback.

### D-004 — Model-agnostic, versioned inference contract
**Accepted** · shared · 2026-12-02
The application only uses normalised result types (detection, segmentation, composition) defined in `contracts/inference/v1`. Model names and versions are metadata only. The frontend never branches on a model architecture.

### D-005 — Mock inference permitted for early frontend work
**Accepted** · shared · 2026-12-02
Until the real inference service exists, the backend uses a mock adapter. Mock results carry `source: "mock"`, and the UI shows a visible **MOCK DATA** label.

### D-006 — Backend: Python 3.12 + FastAPI
**Proposed** · application · 2026-12-02
Python matches the AI workstream, so schemas and test fixtures can be shared, and the team only needs one language for backend and ML. FastAPI generates OpenAPI, which drives frontend type generation. Stack: SQLAlchemy 2.x, Alembic, Pydantic v2, uv, ruff, mypy, pytest.

### D-007 — Frontend: React + TypeScript + Vite SPA
**Proposed** · application · 2026-12-02
A plain single-page app is enough for an authenticated, data-heavy tool, and there is no SEO requirement. Stack: React Router, TanStack Query, react-hook-form + zod, a typed client generated from OpenAPI, MSW for mocks, Vitest and Playwright. No 3D or animation libraries in MVP.

### D-008 — PostgreSQL 16 as the system of record
**Proposed** · application · 2026-12-02
Relational integrity fits the traceability chain. JSONB holds versioned prediction payloads. PostGIS is deferred until site geometry needs it.

### D-009 — S3-compatible object storage with presigned uploads
**Proposed** · application · 2026-12-02
Media goes directly from browser to storage through presigned URLs, so the API never streams large files. MinIO runs locally and any S3-compatible service is used in hosted environments.

### D-010 — Postgres-backed job queue for inference jobs (MVP)
**Proposed** · application · 2026-12-02
Jobs are rows in `model_run`. A worker claims them with `SELECT … FOR UPDATE SKIP LOCKED`. This avoids running Redis or a broker locally and in MVP hosting. Revisit if throughput requires it.

### D-011 — Organisation-scoped multi-tenancy with role-based memberships
**Proposed** · application · 2026-12-02
Every tenant-owned row has `organization_id`. Access is granted through `Membership(role)`. Scoping is enforced in the service and repository layer, and Postgres row-level security may be added later. See `docs/02-architecture/AUTH_AND_ACCESS_CONTROL.md`.

### D-012 — Session-cookie authentication for MVP
**Proposed** · application · 2026-12-02
The SPA and API share one site, so an httpOnly secure session cookie is simpler and safer than browser-stored JWTs. A managed identity provider (OIDC) can replace local passwords later without changing the authorisation model.

### D-013 — Code identifiers use US spelling of entity names; prose uses British English
**Proposed** · shared · 2026-12-02
Entity names follow the brief (`Organization`), so tables are `organization` and API paths are `/organizations`. Documentation prose uses British English.
