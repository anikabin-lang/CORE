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

### D-006 — Backend: Python 3.14 + FastAPI
**Proposed** · application · 2026-12-02 · revised 2026-12-03
Python matches the AI workstream, so schemas and test fixtures can be shared, and the team only needs one language for backend and ML. FastAPI generates OpenAPI, which drives frontend type generation. Stack: FastAPI 0.165.x, SQLAlchemy 2.1.x, Alembic 1.20.x, Pydantic v2, uv, ruff, mypy, pytest.
*Revision 2026-12-03:* the baseline moves from 3.12 to **3.14**, because 3.12 and 3.13 now receive security fixes only, while 3.14 receives bug fixes until 2030-10 (devguide.python.org, checked 2026-12-03). If a required dependency lacks 3.14 wheels on macOS/ARM64 or Windows/AMD64 in Task 02, the baseline is **3.13**. The ML service may use its own Python version.

### D-007 — Frontend: React + TypeScript + Vite SPA
**Proposed** · application · 2026-12-02 · revised 2026-12-03
A plain single-page app is enough for an authenticated, data-heavy tool, and there is no SEO requirement. Stack: React Router, TanStack Query, react-hook-form + zod, a typed client generated from OpenAPI, MSW for mocks, Vitest and Playwright. No 3D or animation libraries in MVP.
*Revision 2026-12-03, baselines:*
- React 19.
- TypeScript 6.0. TypeScript 7, the native compiler, comes later, once lint tooling supports it.
- Vite 8.
- React Router 8 in data/declarative SPA mode, with 7.x as the fallback if Task 10 finds SPA mode unsupported.
- TanStack Query 5.
- Node.js **24 LTS**. 22's support window ends soonest. 26 is newer; check its corepack bundling before adopting it.
- pnpm 12, pinned in `packageManager`.

### D-008 — PostgreSQL 18 as the system of record
**Proposed** · application · 2026-12-02 · revised 2026-12-03
Relational integrity fits the traceability chain. JSONB holds versioned prediction payloads. PostGIS is deferred until site geometry needs it.
*Revision 2026-12-03:*
- The baseline is **PostgreSQL 18** (18.7 locally; supported until 2030-11), not 16.
- 19.0 was released on 2026-11-19 and is deliberately not adopted yet.
- The official 18 image keeps data under `/var/lib/postgresql/18/docker`, so the Compose volume mounts `/var/lib/postgresql`.

### D-009 — S3-compatible object storage with presigned uploads
**Proposed** · application · 2026-12-02 · revised 2026-12-03
Media goes directly from browser to storage through presigned URLs, so the API never streams large files. Any S3-compatible service is used in hosted environments.
*Revision 2026-12-03:*
- **SeaweedFS** (`chrislusf/seaweedfs:4.56`, Compose service `s3`) replaces MinIO as the proposed local default. The MinIO community repository was archived on 2026-04-25, and the community edition is now distributed as source only.
- Storage is reached only through the S3 API with `S3_*` settings, so it can be replaced without application changes.
- URLs are signed separately for the browser (`S3_PUBLIC_ENDPOINT_URL`) and for other containers (`S3_INTERNAL_ENDPOINT_URL`), with path-style addressing.
- Result of `infrastructure/scripts/check-local-env.sh` on 2026-12-03:
  - all essential checks **pass natively on macOS/ARM64**;
  - they also pass on the AMD64 images under emulation on that Mac (not a native result).
- A native Windows/AMD64 run by Krish is **pending**. **Garage** is the fallback if it fails.

### D-010 — Postgres-backed job queue
**Proposed** · application · 2026-12-02 · revised 2026-12-03
A Postgres-backed queue avoids running Redis or a broker locally and in MVP hosting. Revisit if throughput requires it.
*Revision 2026-12-03:* the original design treated each `model_run` row as the job. It is replaced by separate records with separate responsibilities:

| Record | Responsibility |
|---|---|
| `model_run` | The user's request and the status rollup |
| `model_run_input` | The outcome for each media item |
| `model_run_chunk` | One inference request. Its ID is the stable `request_id` |
| `job` | Queue row |
| `job_execution` | One attempt. Its ID is the lease token |

- Job targets are **typed foreign keys** (`model_run_chunk_id`, `media_asset_id`) with a `CHECK` per kind (`inference_chunk`, `media_rendition`, `media_pending_expiry`). There is no generic target reference.
- Workers claim through the hardened SECURITY DEFINER function `core.claim_next_job`, which uses `FOR UPDATE SKIP LOCKED` and reclaims expired leases inline.
- State machines, rollup precedence and transaction boundaries: `DATA_FLOW.md` §4–6. Schema: `DATABASE.md` §4.5.

### D-011 — Organisation-scoped multi-tenancy with role-based memberships
**Proposed** · application · 2026-12-02 · revised 2026-12-03
Every tenant-owned row has `organization_id`. Access is granted through `Membership(role)`. Scoping is enforced in the service and repository layer. See `docs/02-architecture/AUTH_AND_ACCESS_CONTROL.md`.
*Revision 2026-12-03:* defence in depth starts **from the baseline migration**, not "later":
- **Composite tenant foreign keys** (`(organization_id, parent_id)`).
- **Forced row-level security** on every tenant table. The tenant context is set per transaction with `set_config('app.org_id', …, true)`, so it is safe on pooled connections and fails closed when unset.
- **Roles:**

  | Role | Login | Owns tables | BYPASSRLS | Used by |
  |---|---|---|---|---|
  | `core_migrator` | yes | yes | yes | Migrations only |
  | `core_app` | yes | no | no | API and worker |
  | `core_job_claimer` | no | no (owns only the claim function) | no | Nobody directly. It owns the claim function and has narrow privileges on `job` and `job_execution` only |

- The claim function has a fixed `search_path` (`pg_catalog, pg_temp`), schema-qualified objects, `EXECUTE` revoked from `PUBLIC` and granted to `core_app` only.
- Implementation note (Task 03): the three roles exist with these attributes. `core_job_claimer`'s schema and table grants, and `core_migrator`'s membership of it, are added with the claim function in Task 06.

Details: `AUTH_AND_ACCESS_CONTROL.md` §5.

### D-012 — Session-cookie authentication for MVP
**Proposed** · application · 2026-12-02
The SPA and API share one site, so an httpOnly secure session cookie is simpler and safer than browser-stored JWTs. A managed identity provider (OIDC) can replace local passwords later without changing the authorisation model.

### D-013 — Code identifiers use US spelling of entity names; prose uses British English
**Proposed** · shared · 2026-12-02
Entity names follow the brief (`Organization`), so tables are `organization` and API paths are `/organizations`. Documentation prose uses British English.

### D-014 — India (Delhi-NCR) is the first jurisdiction
**Accepted** · shared · 2026-12-03
The first pilot is in Delhi-NCR. This replaces the UK/EU assumption in the Phase 0A documents. The following are **requirements to validate** with the pilot customer and legal counsel:
- the C&D Waste Management Rules 2025;
- the phased commencement of the DPDP Act and Rules;
- data residency, GPS and photo privacy, and consent for training.

CORE makes no compliance claim. See `CONTEXT.md`.

### D-015 — Inspection-centred domain model
**Proposed** · application · 2026-12-03
An `inspection` belongs to exactly one pre-demolition survey **or** one incoming load (enforced with a `CHECK`). Media, model runs and reviews hang off the inspection. This replaces the polymorphic `subject_type/subject_id` on `media_asset`. Both workflows share one pipeline: building → survey → inspection, and load → inspection, then media → prediction → review. See `DATABASE.md` §4.4.

### D-016 — Append-only predictions under retry and cancellation
**Proposed** · application · 2026-12-03
This applies D-003 to retries.
- No retry deletes or replaces predictions. Finalisation is insert-once (a unique key on chunk, media and result index) and guarded by the lease.
- Automatic retries reuse the same request ID.
- A user retry creates a new `model_run` (`retry_of_model_run_id`).
- "Current" results are chosen at query time.
- Rollup precedence: all inputs succeeded → `succeeded`; some succeeded → `partially_succeeded`; none succeeded with cancellation requested → `cancelled`; otherwise `failed`.

### D-017 — Pre-demolition component inventory is in Phase 1
**Proposed** · shared · 2026-12-03 · Krish to confirm the roadmap change
Both central workflows are Phase 1 scope, so buildings, surveys and the component inventory move from Phase 3/4+ into Phase 1.1. A `component_inventory_item` is a physical, human-confirmed record. Its evidence links to photos and **reviewed** detections only, and raw predictions never become inventory. Minimum fields: category, quantity/unit, location, condition, reuse potential, dimensions with their basis, status. A full component passport stays out of Phase 1. See `DATABASE.md` §4.6.

### D-018 — Load origins from other organisations are declared, not linked
**Proposed** · application · 2026-12-03
A facility records a load's origin on its own `incoming_load`:
- `origin_kind`;
- a same-org `origin_project_id` only;
- free-text organisation, site, reference, registration and transport-document fields, with the declared-by and recorded-by details.

There is never a foreign key to another tenant's rows. Controlled linking between organisations is a future `cross_org_link` that the source organisation accepts (Phase 4+). See `DATABASE.md` §4.3.

### D-019 — Value basis on reported values
**Proposed** · application · 2026-12-03
Values carry `predicted`, `reviewed`, `measured` or `declared`. Reusable components (inventory `reuse_potential`), recyclable materials and other recovered outputs are kept distinct.

### D-020 — Inference request identity, idempotency and recovery
**Proposed** · application side: application · service behaviour: **shared, pending Krish** · 2026-12-03

**Application side (decided by the application workstream):**
- `request_id` = `model_run_chunk.id`, stored before any network call.
- `request_fingerprint` = SHA-256 of the request content, excluding signed URLs and `attempt_id`.
- `attempt_id` = `job_execution.id`, for logs only.
- Object keys are scoped to the attempt (`.../executions/{execution_id}/...`), so stale workers cannot overwrite authoritative output.
- An `Idempotency-Key` header on `POST /model-runs` and `/media/upload-intents`.

**Proposed for the inference service (needs Krish's agreement):**
- Same ID and fingerprint → no new work; replay the stored state.
- Same ID and a different fingerprint → `409 request_fingerprint_mismatch`.
- `GET /v1/inferences/{request_id}`.
- At least 7 days' retention.
- Refreshed signed URLs on a repeat request are applied only if media hasn't been fetched yet, or the request failed only on media access.
- The SHA-256 of each rendition is verified.

See `DATA_FLOW.md` §5.

### D-021 — Marking the inference contract as a draft
**Proposed** · shared · 2026-12-03 · **pending Krish**
D-004 (Accepted) is **not** amended by this entry. Two options:
1. Introduce `contracts/inference/v0/` and amend D-004.
2. **(Recommended)** Keep `v1/`, with `contract_version: "1.0-draft.N"`. While it is a draft, breaking changes are allowed inside `v1/` with a bumped draft number, as an exception to the AGENTS.md "version bump" rule. Freeze to `1.0` at the first real integration (Phase 2).

No schemas or taxonomies are created until this is agreed.

### D-022 — Phase numbering
**Proposed** · shared · 2026-12-03
Phase 1 has sub-phases:
- 1.0, architecture alignment;
- 1.1, the application walking skeleton, made of Tasks 01–12;
- optionally 1.2, if the frontend flows are split out.

Phases 2+ keep their names. See `ROADMAP.md`.

### D-023 — Authentication details: sessions, CSRF, throttling, invitations
**Proposed** · application · 2026-12-03
Implements D-012 and AUTH §4 (Task 04). Choices the architecture left open:
- **Sessions:** 256-bit random token in an HttpOnly cookie (`SameSite=Lax; Path=/`, `Secure` and the `__Host-` prefix outside local/test). Only its SHA-256 is stored. Idle (12 h) and absolute (7 days) expiry are checked in SQL on every request; expired rows are deleted. Login and invitation acceptance always issue a new session and delete the presented one. Permissions are not stored in the session: membership and role are read on every request, so role changes and revocations apply immediately.
- **CSRF:** `X-CSRF-Token` on every POST/PUT/PATCH/DELETE, enforced app-wide. Without a session it must equal the readable CSRF cookie (double submit; covers login). With a session it must also equal a token derived from the session token, so a cookie planted by a sibling site cannot pass.
- **Login throttling in PostgreSQL** (no Redis): `auth_throttle` counts attempts per account and per client IP in a fixed window, keyed by SHA-256. The count is committed before the password is checked, atomically (`INSERT … ON CONFLICT`). Over the limit the answer is 429 with `Retry-After`, for known and unknown accounts and even with the right password. Success resets the account counter. Defaults: 5 per account and 50 per IP per 15 minutes.
- **Login audit:** `auth_event`, a global append-only table (sign-in success and failure, throttling, sign-out), because `audit_event` needs an organisation. `core_app` may only insert into it. Tenant actions (invitations, membership changes, organisation creation) stay in `audit_event`.
- **Invitations:** the token reaches the invitee only by e-mail, in the URL fragment. Acceptance sets only `app.invitation_token_hash`, and a SELECT-only RLS policy then shows exactly that invitation. The organisation is read from that row, the row is locked and re-checked, and the membership is activated in the same transaction. A password can be set only when the account has none, so an invitation can never take over an existing account. An existing account must be signed in as itself to accept.
- **Organisation creation:** no self-service sign-up. An operator runs `python -m app.admin.create_organization`, which creates the organisation and invites its first `org_admin`, as `core_app`.
- **E-mail:** behind an adapter. The development backend prints to the console and is refused when hosted. A real provider is a later decision.
- **Path:** the current user is `GET /api/v1/auth/me` (was `/api/v1/me` in API_CONTRACTS).

### D-024 — Core domain details: inspection states, media ownership, weighbridge tickets
**Proposed** · application · 2026-12-03
Implements DATABASE.md §4.2–4.4 (Task 05, migration `0003`). Where the brief and the earlier design differed, this is what was built:
- **Inspection states** are `open | completed | void` (was `open | closed`). `void` keeps a mistaken inspection without deleting it and needs a reason. Both are final. Only `open` inspections accept new media; a database trigger enforces this under a row lock, and Task 08 must apply the same rule to model runs (`lock_open_inspection`).
- **Media ownership.** A `media_asset` has exactly one owner through typed keys: an inspection, or, for documents only (challans, delivery notes, photographed paper), the load itself. No polymorphic subject. The storage key is fixed to `orgs/{org}/media/{id}/original.{ext}` by a CHECK. Owner, kind and key can never be updated.
- **Weighbridge tickets** may be net-only, or gross and tare with `net = gross − tare` (DATABASE.md had `net_kg` generated, which ruled out net-only tickets). Values are stored in kg; `entered_unit` (`kg | t`) records the ticket's unit. Records add `ticket_reference`, `recorded_by` and a `correction_reason` required with `supersedes_id`. A correction supersedes one record **of the same load** (three-column FK), at most once. Records stay append-only. Weights are serialised as JSON **strings** to keep decimal precision.
- **Value basis in the API:** origin blocks are labelled `declared`, weighbridge records `measured` (D-019). Nothing estimated from images is reported as a weight.
- **Survey chain.** A survey stores only `building_id`; its project and site follow through composite keys, so they cannot disagree. A named surveyor must be a member of the organisation (composite FK to `membership`).
- **State machines and side effects** are in `DATA_FLOW.md` §4.6. A first inspection moves a `draft` survey to `in_progress`, and a `received` or `reviewed` load to `inspecting`.
- **API scope:** create, list and get for sites, projects, buildings, surveys, loads and inspections; `PATCH` changes status only. Editing other fields (including load origin) is deferred. Media is read-only over HTTP; media is created by `POST /media/upload-intents` in Task 07, which uses the media service built here. Ids of another organisation in a path give `404`; in a body they give `422` (unknown reference).
- **Database privileges:** `core_app` has SELECT and INSERT on the domain tables, UPDATE only on listed columns (never ownership or parent columns), and no DELETE.

