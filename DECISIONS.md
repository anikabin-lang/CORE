# Decision Log

Newest decisions go at the bottom. **Accepted** entries describe current practice. **Proposed** entries are the working default: either workstream can revise one by updating its entry, with no separate approval step.

Format: `D-NNN — Title` · status · owner · date, then context, decision and consequences.

---

### D-001 — Monorepo with workstream-owned directories

**Accepted** · shared · 2026-12-02
One repository holds both workstreams. Top-level directories map to the application and AI workstreams. This keeps the inference contract and the application in one place and avoids cross-repo version drift.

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
_Revision 2026-12-03:_ the baseline moves from 3.12 to **3.14**, because 3.12 and 3.13 now receive security fixes only, while 3.14 receives bug fixes until 2030-10 (devguide.python.org, checked 2026-12-03). If a required dependency lacks 3.14 wheels on macOS/ARM64 or Windows/AMD64 in Task 02, the baseline is **3.13**. The ML service may use its own Python version.

### D-007 — Frontend: React + TypeScript + Vite SPA

**Proposed** · application · 2026-12-02 · revised 2026-12-03
A plain single-page app is enough for an authenticated, data-heavy tool, and there is no SEO requirement. Stack: React Router, TanStack Query, react-hook-form + zod, a typed client generated from OpenAPI, MSW for mocks, Vitest and Playwright. No 3D or animation libraries in MVP.
_Revision 2026-12-03, baselines:_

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
_Revision 2026-12-03:_

- The baseline is **PostgreSQL 18** (18.7 locally; supported until 2030-11), not 16.
- 19.0 was released on 2026-11-19 and is deliberately not adopted yet.
- The official 18 image keeps data under `/var/lib/postgresql/18/docker`, so the Compose volume mounts `/var/lib/postgresql`.

### D-009 — S3-compatible object storage with presigned uploads

**Proposed** · application · 2026-12-02 · revised 2026-12-03
Media goes directly from browser to storage through presigned URLs, so the API never streams large files. Any S3-compatible service is used in hosted environments.
_Revision 2026-12-03:_

- **SeaweedFS** (`chrislusf/seaweedfs:4.56`, Compose service `s3`) replaces MinIO as the proposed local default. The MinIO community repository was archived on 2026-04-25, and the community edition is now distributed as source only.
- Storage is reached only through the S3 API with `S3_*` settings, so it can be replaced without application changes.
- URLs are signed separately for the browser (`S3_PUBLIC_ENDPOINT_URL`) and for other containers (`S3_INTERNAL_ENDPOINT_URL`), with path-style addressing.
- Result of `infrastructure/scripts/check-local-env.sh` on 2026-12-03:
  - all essential checks **pass natively on macOS/ARM64**;
  - they also pass on the AMD64 images under emulation on that Mac (not a native result).
- A native Windows/AMD64 run by Anika is **pending**. **Garage** is the fallback if it fails.

### D-010 — Postgres-backed job queue

**Proposed** · application · 2026-12-02 · revised 2026-12-03
A Postgres-backed queue avoids running Redis or a broker locally and in MVP hosting. Revisit if throughput requires it.
_Revision 2026-12-03:_ the original design treated each `model_run` row as the job. It is replaced by separate records with separate responsibilities:

| Record            | Responsibility                                           |
| ----------------- | -------------------------------------------------------- |
| `model_run`       | The user's request and the status rollup                 |
| `model_run_input` | The outcome for each media item                          |
| `model_run_chunk` | One inference request. Its ID is the stable `request_id` |
| `job`             | Queue row                                                |
| `job_execution`   | One attempt. Its ID is the lease token                   |

- Job targets are **typed foreign keys** (`model_run_chunk_id`, `media_asset_id`) with a `CHECK` per kind (`inference_chunk`, `media_rendition`, `media_pending_expiry`). There is no generic target reference.
- Workers claim through the hardened SECURITY DEFINER function `core.claim_next_job`, which uses `FOR UPDATE SKIP LOCKED` and reclaims expired leases inline.
- State machines, rollup precedence and transaction boundaries: `DATA_FLOW.md` §4–6. Schema: `DATABASE.md` §4.5.

### D-011 — Organisation-scoped multi-tenancy with role-based memberships

**Proposed** · application · 2026-12-02 · revised 2026-12-03
Every tenant-owned row has `organization_id`. Access is granted through `Membership(role)`. Scoping is enforced in the service and repository layer. See `docs/02-architecture/AUTH_AND_ACCESS_CONTROL.md`.
_Revision 2026-12-03:_ defence in depth starts **from the baseline migration**, not "later":

- **Composite tenant foreign keys** (`(organization_id, parent_id)`).
- **Forced row-level security** on every tenant table. The tenant context is set per transaction with `set_config('app.org_id', …, true)`, so it is safe on pooled connections and fails closed when unset.
- **Roles:**

  | Role               | Login | Owns tables                       | BYPASSRLS | Used by                                                                                                 |
  | ------------------ | ----- | --------------------------------- | --------- | ------------------------------------------------------------------------------------------------------- |
  | `core_migrator`    | yes   | yes                               | yes       | Migrations only                                                                                         |
  | `core_app`         | yes   | no                                | no        | API and worker                                                                                          |
  | `core_job_claimer` | no    | no (owns only the claim function) | no        | Nobody directly. It owns the claim function and has narrow privileges on `job` and `job_execution` only |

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

**Proposed** · shared · 2026-12-03 · Anika to confirm the roadmap change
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

**Proposed** · application side: application · service behaviour: **shared, pending Anika** · 2026-12-03

**Application side (decided by the application workstream):**

- `request_id` = `model_run_chunk.id`, stored before any network call.
- `request_fingerprint` = SHA-256 of the request content, excluding signed URLs and `attempt_id`.
- `attempt_id` = `job_execution.id`, for logs only.
- Object keys are scoped to the attempt (`.../executions/{execution_id}/...`), so stale workers cannot overwrite authoritative output.
- An `Idempotency-Key` header on `POST /model-runs` and `/media/upload-intents`.

**Proposed for the inference service (needs Anika's agreement):**

- Same ID and fingerprint → no new work; replay the stored state.
- Same ID and a different fingerprint → `409 request_fingerprint_mismatch`.
- `GET /v1/inferences/{request_id}`.
- At least 7 days' retention.
- Refreshed signed URLs on a repeat request are applied only if media hasn't been fetched yet, or the request failed only on media access.
- The SHA-256 of each rendition is verified.

See `DATA_FLOW.md` §5.

### D-021 — Marking the inference contract as a draft

**Proposed** · shared · 2026-12-03 · **pending Anika**
D-004 (Accepted) is **not** amended by this entry. Two options:

1. Introduce `contracts/inference/v0/` and amend D-004.
2. **(Recommended)** Keep `v1/`, with `contract_version: "1.0-draft.N"`. While it is a draft, breaking changes are allowed inside `v1/` with a bumped draft number, as an exception to the "version bump" rule. Freeze to `1.0` at the first real integration (Phase 2).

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
- **Organisation creation:** no self-service sign-up in Phase 1.1. An operator runs `python -m app.admin.create_organization`, which creates the organisation and invites its first `org_admin`, as `core_app`. _(Amended by accepted D-047 to add `PUBLIC_REGISTRATION_ENABLED`-gated public self-registration for new organisations while keeping existing-organisation joins invitation-only.)_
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

### D-025 — Job queue and worker: claim privileges, fencing, retries

**Proposed** · application · 2026-12-03
Implements D-010, DATABASE.md §4.5 and AUTH §5.4–5.5 (Task 06, migration `0004`). PostgreSQL is the queue; no broker. Choices the design left open:

- **Kinds now:** `media_pending_expiry` and `media_rendition`, both targeting `media_asset` through a composite tenant FK. Python's `JobKind` must equal the table's CHECK and the kinds the claim function accepts (tested). `inference_chunk` and `model_run_chunk_id` arrive in Task 08 with `model_run_chunk`. That migration adds the column and CHECKs and **drops and recreates** `core.claim_next_job` (as `core_job_claimer`, via `SET ROLE`) to add the column to its result. No jobs are enqueued yet: Task 07's upload flow is the first caller. No `priority` column: nothing needs it yet.
- **Claimer membership:** the bootstrap makes `core_migrator` the only member of `core_job_claimer`, `WITH INHERIT FALSE, SET TRUE, ADMIN FALSE`, and revokes any other membership. Migration `0004` refuses to run without it. The migrator never holds the claimer's privileges; it uses `SET ROLE` only to drop the function. `core_job_claimer` gets `CREATE` on `core` only for the moment of `ALTER FUNCTION … OWNER`.
- **Claimer RLS (narrower than AUTH §5.4's sketch):** column grants only, on `job` and `job_execution` only. Its SELECT policies show unfinished rows (`queued`/`running` jobs, `running` executions) plus the rows it finished in its own transaction (`finished_at = now()`). PostgreSQL requires that last part: an UPDATE whose WHERE reads the table must leave a row its SELECT policy shows. Its UPDATE policies allow only the moves the function makes (job → `running`/`failed`, execution → `lost`). FORCE RLS applies to it as to any non-owner, and a test shows that without its policy the function sees nothing.
- **Only the claim function starts an execution.** `core_app` has no INSERT on `job_execution`; it inserts jobs through column grants (so a new job is always `queued` with no attempts); and a trigger refuses a new non-null `current_execution_id` from any role but the claimer. Jobs and executions are never deleted. Final states never change, and an execution only moves once from `running`.
- **Fencing:** the execution id is the token. Heartbeat, finish, fail and cancel run in short tenant transactions as `core_app`. Finish and fail lock the job row and act only if it is `running` with that execution; otherwise they write nothing and return `not_current`, which also makes duplicate finalisation harmless. A handler's domain writes are an `apply` callback run inside the finishing transaction, so a stale worker never writes results. A finish is accepted while the token is still current, even after the lease time if nobody reclaimed it. The worker self-fences: with no successful heartbeat for a whole lease, it cancels its handler.
- **Retries:** a retryable failure re-queues the job with `available_at = now() + min(base · 2^(attempt−1), max)` (defaults: 30 s, max 1 h) while `attempts < max_attempts` (default 3). After that the job fails with `attempts_exhausted`, as does an expired lease on the last attempt. `PermanentJobError` fails at once. An unexpected exception is retryable `unexpected_error`, and only its class name is stored and logged, never its message. Error codes match `^[a-z][a-z0-9_]{0,63}$`; details are capped at 500 characters.
- **Outcomes:** _succeeded_ (job and execution `succeeded`); _rescheduled_ (execution `failed`, job back to `queued` with a later `available_at`); _failed_ (job `failed`: permanent error or attempts exhausted); _lost_ (an execution whose lease expired and was reclaimed); _cancelled_ (job and any running execution `cancelled`, which fences the worker out).
- **Enqueue** takes the caller's session and never commits, so a job exists only if the domain change commits. It is idempotent per (organisation, kind, target).
- **Worker:** `uv run python -m app.worker`, as `core_app`. It claims only kinds with a registered handler; with none (as now) it idles with a warning. On SIGINT/SIGTERM it stops claiming, allows `WORKER_SHUTDOWN_GRACE_S` for the running job, then cancels it and records a retryable `worker_shutdown` failure. `role_problems()` (worker start and `/readyz`) now also refuses a role that owns functions in `core` or is a member of any role. An exception that escapes one iteration is logged by class name and the loop continues.
- **Known limitations (accepted for the pilot):**
  - One job at a time per worker process; scale by running more processes.
  - Claim order is `available_at` across all organisations, with no per-organisation fairness or priority: one organisation's backlog can delay another's.
  - A `worker_shutdown` failure uses up an attempt, so repeated restarts during long jobs can exhaust a job.
  - Jobs and executions are never deleted (triggers refuse it); retention needs a later decision and migration.
  - The kind list is in the table CHECK and in the claim function, so every new kind recreates the function (via `SET ROLE core_job_claimer`).
  - Self-fencing uses the worker's monotonic clock while leases use the database's `now()`, so a stale handler may run briefly past its lease. Its database writes are still fenced; its object-storage writes must stay in its own execution prefix (Task 07/08).
  - A lost connection during finalisation leaves the job to lease expiry (up to `JOB_LEASE_S`) before it is retried.
  - `/readyz` and the worker refuse an application role that is a member of any role. A hosted PostgreSQL that adds memberships (e.g. `pg_monitor`) to the app role will need this check revisited.

### D-026 — Media uploads: intents, verification, expiry and renditions

**Proposed** · application · 2026-12-03
Implements FILE_STORAGE_AND_MEDIA §3–§5 and API_CONTRACTS §3.1 (Task 07, migration `0005`). Choices the design left open:

- **Libraries:** `boto3` (S3 API, presigning), `Pillow` and `pillow-heif` (decoding and renditions). boto3 runs in worker threads behind its own `anyio.CapacityLimiter` (`S3_MAX_CONCURRENCY`), separate from the Argon2 pool. **Licence flag (legal/product):** the `pillow-heif` binary wheels are GPLv2, because they bundle the x265 encoder; libheif and libde265 are LGPLv3. HEVC decoding may also carry patent obligations. This is acceptable for local development and the pilot build, but it needs a licence and patent review before CORE is distributed or hosted commercially. `MEDIA_HEIC_ENABLED=false` removes HEIC from the accepted types and does not register the decoder.
- **Statuses:** `pending → uploaded | rejected | expired | cancelled`, and `uploaded → deleted`. A trigger enforces these moves, and keeps `sha256` and `verified_at` immutable once an asset leaves `pending`. `expired` and `cancelled` are new in `0005`. `rejected` records a `rejection_code` (`size_mismatch`, `content_type_mismatch`, `content_mismatch`, `checksum_mismatch`). `processing_status` is `queued | succeeded | failed | not_applicable`. Reads report `failed` when the asset is still `queued` but its rendition job has failed (attempts exhausted), so a job's final failure never needs a second write.
- **Contracts:**
  - `POST /orgs/{org}/media/upload-intents` (one owner: an inspection that is open, or a load, which accepts documents only; up to `MEDIA_MAX_FILES_PER_INTENT` files) requires an **`Idempotency-Key`**. The key, the request hash and the response are stored in the same transaction as the assets and their expiry jobs. A replay returns the same assets, signed afresh, and the same key with a different body is `409 idempotency_key_reused`.
  - `POST /media/{id}/complete {sha256}` and `POST /media/{id}/abort` are idempotent.
  - `GET /media`, `GET /media/{id}` return short-lived signed URLs for uploaded assets.
  - Keys, the bucket name and multipart upload ids are never response fields; they appear only inside the short-lived signed URLs. GPS is never returned. The server generates every key: `orgs/{org}/media/{id}/original.{ext}`.
- **Write-once originals:** single PUTs are signed with `Content-Type`, `Content-Length` and `If-None-Match: *`, and multipart completion uses `If-None-Match: *`. An original can therefore be written once and never replaced, and a second PUT gets `412`. The compatibility check covers both.
- **Multipart above 16 MB** (`MEDIA_MULTIPART_THRESHOLD_BYTES`, parts of `MEDIA_MULTIPART_PART_BYTES`). This replaces FILE_STORAGE §3's "single PUT up to 100 MB, multipart deferred". The server creates the upload and signs every part with its exact length. On `complete` it lists the parts and requires exactly the planned numbers and sizes, then completes the upload itself; the client never sends ETags.
- **Verification is a streamed SHA-256 of the stored object,** compared with the client's hash, the declared size and the declared type (magic bytes). Multipart ETags and S3 composite checksums are not content hashes, so they are not used. No transaction is open during S3 calls. The final step locks the row and accepts only a still-`pending` asset, so completion and expiry can race safely in either order. A completion never revives an expired asset.
- **Expiry:** `media_pending_expiry` is enqueued with each asset, due at `upload_expires_at` (`MEDIA_UPLOAD_WINDOW_S`, 24 h). It expires only an asset that is still `pending`, aborts its multipart uploads, deletes the original (missing objects are fine) and sets `objects_removed_at`. It also cleans `rejected` and `cancelled` assets. Storage failures retry. There is no bucket-wide sweeper.
- **Renditions:** `media_rendition` is queued for JPEG, PNG, WebP and HEIC. Documents and videos are `not_applicable`; video processing is not implemented. The job:
  - checks the original's SHA-256 again;
  - applies the EXIF orientation;
  - converts to sRGB (ICC profile; alpha flattened on white);
  - strips all metadata;
  - writes a preview (`MEDIA_PREVIEW_MAX_PX`, 2048) and a thumbnail (`MEDIA_THUMBNAIL_MAX_PX`, 512) as JPEG, under `.../renditions/{execution_id}/`;
  - records the keys, sizes and SHA-256 hashes only in the fenced apply. CHECKs require those keys to be under the asset's `renditions/` prefix.

  The preview uses the `rendition_*` columns (D-024) and is the image that inference will use. Its size limit is still to be decided (`INFERENCE_RENDITION_MAX_PX`). A file that cannot be decoded is a handled outcome (`failed` with a code, no retries).

- **Jobs:** `jobs.fenced()` runs a step in a transaction that has locked a still-current execution, without finishing it. Expiry uses it to change status before its S3 deletes.
- **GPS** is read from EXIF and stored only if the organisation's `settings.store_gps` is true (default false). `captured_at` is taken from EXIF only when it has a time-zone offset.
- **Known limitations (accepted for the pilot):**
  - `complete` hashes the whole object inside the request, which takes several seconds for a 500 MB video. Moving verification into a job is a later option.
  - Rendition objects written by an execution that never finalised (a stale worker) are left in its execution prefix. Cleaning them up waits for asset deletion.
  - The upload window is computed by the database, while URL lifetimes are signed with the API host's clock. Clock skew shortens or lengthens URLs slightly; the database window always decides.
  - A checksum mismatch rejects the asset permanently. The client starts a new intent.
  - Asset deletion (`uploaded → deleted`), duplicate-hash warnings and automatic blurring are not implemented.

### D-027 — Model runs, mock inference, predictions and reviews

**Proposed** · application · 2026-12-03 · mock defaults **pending Anika**
Implements DATABASE §4.5, DATA_FLOW §5 and API_CONTRACTS §3.2–3.5 (Task 08, migration `0006`). D-004 (Accepted) is **not** amended and no shared contract or taxonomy is published: everything below the "pending Anika" list is a labelled mock default inside the backend (`app/modules/inference/`), written so it can be replaced.

- **Schema:** `model_run`, `model_run_chunk` (its id is the stable inference `request_id`; the fingerprint is immutable), `model_run_input` (a snapshot of exactly what was sent: rendition key, SHA-256, width, height, preprocessing version), `prediction` (append-only), `human_review` (append-only). Composite organisation foreign keys, FORCE RLS and no delete or truncate on any of them; `core_app` can update only the state columns of the run, chunk and input tables, and triggers refuse illegal moves and any change to a terminal row. An input must reference media of its run's inspection (composite FK `media_asset (organization_id, inspection_id, id)`).
- **D-024:** a run is created only for an `open` inspection, under `lock_open_inspection`, with a `BEFORE INSERT` guard in the database.
- **Jobs:** `inference_chunk` has a typed `job.model_run_chunk_id` (one job per chunk, no polymorphic target). The kind CHECK, the target CHECK, the guard function and `core.claim_next_job` were recreated exactly as in D-025 (`core_job_claimer` ownership, column grants, FORCE RLS, leases, fencing). `jobs.fail(..., on_failed=...)` and the `FailureAware` handler protocol let a chunk fail with its job. Lock order is always job → chunk → run.
- **Prediction types are `instance`, `region` and `composition`,** replacing `detection | segmentation` in DATABASE §4.5: an _instance_ is a countable object (box, optional mask), a _region_ is a material area (mask, area fraction), a _composition_ is a set of class fractions. Coordinates are normalised 0–1 in the upright rendition that was sent. Masks are PNGs in object storage (key, size and SHA-256 in the payload, never base64).
- **Rendition provenance:** `media_asset.rendition_version` (`core-preview-1`, set by the rendition worker) is copied to each input as its preprocessing version. The preview size stays `MEDIA_PREVIEW_MAX_PX`; nothing fixes 2048.
- **API:** create and retry **require an `Idempotency-Key`** (same body replays, a different body is `409`). `POST /model-runs` (202), `GET /model-runs`, `/{id}`, `/{id}/inputs`, `/{id}/predictions`, `POST /{id}/cancel`, `POST /{id}/retry`, `GET /predictions/{id}`, `POST/GET /predictions/{id}/reviews`, `POST/GET /media/{id}/reviews` (added detections). Starting and cancelling a run needs `inspection.write`; reviewing needs `review.submit`; reading needs `org.read`.
- **Execution:** the worker re-signs the rendition URLs on every dispatch and recomputes the fingerprint, which excludes URLs, expiry and attempt id. No transaction is open during inference or S3 calls. Masks and `raw_result.json` are written under `.../chunks/{chunk}/executions/{execution}/`; only the fenced finalisation records them and inserts predictions (`ON CONFLICT DO NOTHING`), so duplicate delivery and stale executions change nothing. Transient whole-request failures retry at job level; a permanent per-item error finishes only that input. Terminal states never reopen. Run status: all inputs succeeded → `succeeded`; some → `partially_succeeded`; none and cancel requested → `cancelled`; else `failed`. Cancelling never deletes results.
- **Retry:** a user retry is a new run (`retry_of_model_run_id`) with only the failed or cancelled inputs that are still eligible.
- **Reviews:** accepted, corrected (label and/or geometry, validated against the prediction's type and the taxonomy), rejected, and added (a missed detection on an image, no prediction id). Append-only; the current review is the latest. A review never changes a prediction and never creates an inventory record (Task 09).
- **Reconciliation:** a job the claim function fails by itself (lease expired on the last attempt) cannot call `on_failed`. Cancel, retry and the explicit `POST /model-runs/{id}/reconcile` repair such a run; **reads never write** (Task 09 follow-up).
- **`ObjectStorage.presign_get_for_service`** signs with `S3_ENDPOINT_URL`, because the in-process mock runs on the host. The internal endpoint stays for the future HTTP adapter.
- **Mock (`source = 'mock'`, `adapter = 'mock'`):** `MockInferenceClient` returns hand-written fixtures chosen by media id and never looks at a photo. It implements the proposed service behaviour: new id accepted, same id and fingerprint returns the stored state without new inference, a different fingerprint is `409 request_fingerprint_mismatch`, GET by id, `410` after retention (`MOCK_INFERENCE_RETENTION_S`, 7 days), SHA-256 checked on every download. Settings: `INFERENCE_CHUNK_SIZE` (8), `INFERENCE_MAX_MEDIA_PER_RUN` (200), `INFERENCE_MIN_CONFIDENCE` (0.25), `INFERENCE_MEDIA_URL_TTL_S`, `INFERENCE_POLL_*`, `MOCK_INFERENCE_ASYNC`.
- **Pending Anika (all are mock defaults today):** contexts (`pre_demolition_components`, `incoming_load_materials`) and their task sets; taxonomies (`mock-components`, `mock-materials`, version `mock-0`); instance-versus-region semantics; box format and mask format in transit (polygons here, PNG after normalisation); coordinate frame; input size and preprocessing version; per-media status and error codes; model and taxonomy provenance fields; replay, request-id and retention behaviour; sync versus async answers; chunk size.
- **Known limitations:**
  - The mock keeps its records in one process, so two workers do not share them. At worst a repeated, free, deterministic mock inference; predictions are still written once.
  - There is no HTTP adapter yet.
  - Execution prefixes of stale executions are left behind (cleanup waits for asset deletion).
  - There is no endpoint for the current result per media across runs, and no `/loads/{id}/composition`.
  - There is no push or SSE; clients poll.
  - A run whose job the claim function failed looks `running` until cancel, retry or `POST /model-runs/{id}/reconcile` repairs it; no worker sweeps for these yet.

### D-028 — Component inventory and evidence

**Proposed** · application · 2026-12-03 · category vocabulary is the **mock** taxonomy, pending Anika
Implements DATABASE §4.6 and DATA_FLOW §7 (Task 09, migration `0007`).

- **Tables:** `component_inventory_item` (one physical component or group of identical ones in one pre-demolition survey) and `component_evidence` (links an item to a photograph, optionally to a prediction and its review). Composite organisation keys, FORCE RLS, no delete or truncate; evidence is append-only; `core_app` updates only descriptive and status columns of an item. `prediction` and `human_review` gain composite unique keys so evidence can state that the prediction belongs to the media and the review to the prediction.
- **Eligibility (service and PostgreSQL trigger):** a prediction supports an item only through its **current** review (latest by time), which must be `accepted` or `corrected`, and only if it is an `instance` (a component; materials are regions and are not inventory). An `added` review may stand alone as evidence. The category of an AI-derived item is the corrected label if the review corrected it, else the prediction's label. Raw, rejected, superseded and unreviewed predictions are refused (`422 detection_not_reviewed`; the database raises `check_violation`). Creation is always an explicit request; inference and review never create items.
- **Category and provenance:** the category must be a label of the mock `mock-components` taxonomy and the item stores `taxonomy_id` and `taxonomy_version` (immutable). `category_basis` is `ai_reviewed` or `manual`. A **manual** item (a person records a component without a detection, e.g. from a drawing or site walk) is supported: it has the same mock category rule, `category_basis = manual`, and optional photographs as evidence. Reusable components stay distinct from recyclable materials through `reuse_potential`; `condition` is always a human field.
- **Evidence rules:** media must be an uploaded image of an inspection of the item's survey (an inspection need not still be open). A detection supports at most one non-withdrawn item (advisory lock, `409 evidence_already_linked`), the same evidence cannot be linked twice to one item, and an item has at most one `primary` evidence. Further photographs and further reviewed detections of the same category (a second photograph of the same door) are added as `supporting` evidence to the same item. There is no endpoint to remove evidence; withdraw the item instead.
- **Lifecycle:** `draft → confirmed | withdrawn`, `confirmed → withdrawn`; withdrawn is final and releases its detections. Draft and confirmed items stay editable (descriptive fields only; category, provenance and survey are fixed); every create, edit, evidence addition, confirmation and withdrawal writes an `audit_event` (field names, not free text). Confirming and withdrawing need `inventory.write` like the other writes (reviewer, project manager, org admin); every member reads.
- **Survey completion:** a survey cannot complete while a draft item exists (`409 survey_has_draft_inventory`); withdrawn and confirmed items do not block. A completed survey's inventory is **frozen** (no creates, edits, evidence, confirmations or withdrawals; `409 survey_completed`). Race safety: every inventory write takes the survey row `FOR SHARE` (service and trigger) and survey completion takes it `FOR UPDATE`, and a trigger on the survey refuses completion with drafts, so neither order can leave a completed survey with a draft item. Short transactions, no I/O inside them.
- **Unresolved, not imposed:** DATA_FLOW §4.6 and §7 say only that the survey completes when no draft items remain; they do not say whether all of the survey's inspections must be `completed` or `void` first. **Proposed default (not enforced): no such rule**, because inspections already govern their own media and a surveyor may finish the inventory from reviewed evidence while an inspection is still open. To be confirmed by the product owner; adding it later is one check in `change_survey_status`.
- **Not built (later tasks):** inventory CSV export, removing evidence, a survey-level "withdraw after completion", bulk creation, passports, marketplace.
- **Limitations:** confirmed items cannot be changed after the survey completes (a reopen rule is undecided); the one-detection-one-item rule uses an advisory lock per detection, so very high contention on one detection serialises; manual items are not constrained to have evidence.

### D-029 — Frontend skeleton

**Proposed** · application · 2026-12-03
Implements FRONTEND_GUIDELINES (Task 10). Choices made while building it:

- **Versions:** React 19.3, TypeScript 6.0 (7.x exists but typed-lint support is still catching up, so the guideline's "6.0 for now" stands), Vite 8, React Router 8 in data mode (SPA mode works; no fallback to 7 needed), TanStack Query 5, `openapi-fetch` + `openapi-typescript`, react-hook-form + zod, Vitest 5 + Testing Library + MSW 3 (tests only), ESLint 10 + Prettier. pnpm 12 is pinned in `packageManager`; Node 24+.
- **Same origin:** the dev server proxies `/api` to the backend, so cookies are same-origin and the backend needs no CORS. A production deployment must serve the app and `/api` from one origin (reverse proxy); that is a deployment task.
- **Auth:** HttpOnly session cookie (backend); CSRF token from login or `GET /auth/csrf`, in memory only, sent as `X-CSRF-Token` on unsafe requests and refreshed once on `csrf_failed`. Nothing in web storage. `401` on a request that needed a session sets a "session ended" notice and the signed-out state; `/auth/me` is the single source of "who am I".
- **Organisations:** the route `/orgs/:orgId/...` is only a request. It is used when it is one of the `/me` memberships **and** `GET /orgs/{id}` succeeds; otherwise a "no access" page is shown and no organisation data is requested. Org-scoped query keys start with `["org", orgId]`, and switching or signing out drops cached data of the previous organisation.
- **Role hints:** the navigation hides "Members" from roles other than `org_admin` (the only role-dependent item so far). This is a UI hint, not a copy of the permission matrix: the backend refuses every unauthorised request.
- **API client:** generated from a committed OpenAPI snapshot (`frontend/openapi.json`, produced by `python -m app.admin.openapi`); CI checks both the snapshot against the application and the generated types against the snapshot.
- **Mock data:** `SourceBadge` shows a yellow **MOCK DATA** badge whenever a record's `source` is `mock` and nothing otherwise. The app is not run on MSW (the whole-app banner in the guidelines is for a later `VITE_USE_MSW` mode).
- **No dialog or menu library:** native elements and a small account menu were enough; a headless library can be added later with its own entry.
- **Not built:** the workflow screens, upload, viewer, overlays, review, inventory screens (Task 11 and later). D-028 and the Anika-dependent decisions are unchanged.
- **Limitations:** the member list, organisation settings and password flows are not built; there is no end-to-end (Playwright) test yet; the production build is not deployed anywhere.

### D-030 — Cinematic Overview route, Three.js and GSAP

**Proposed** · application · 2026-12-03
A dedicated, public, data-free route `/overview` tells CORE's story in four scroll-driven chapters (the building, deconstruction, intelligent scanning, material recovery) and leads into the existing workspace (`/`, which still requires sign-in). No API, route, permission or workflow changed.

- **New dependencies:** `three` (MIT) with `@types/three`, and `gsap` (including its `ScrollTrigger` plugin). Both load only when `/overview` is opened (dynamic imports; the main bundle is unchanged). GSAP is under its own **Standard (no-charge) licence**, not MIT: have it reviewed before commercial distribution, as with D-026.
- **How it works:** one WebGL scene generated in code (no model or texture files, no network). It is a pure function of scroll progress, so it scrubs both ways, and it renders on demand (no idle loop). ScrollTrigger reports scrolling and GSAP eases the progress; the chapter text and the scene use the same reading line, so they stay in step.
- **Honesty (D-005):** the scanning chapter is a staged **illustration**. It shows no confidence, accuracy or count, no model output, and is labelled "Illustrative demonstration · not output from a real model". The tints and outlines come from the category each piece was built as.
- **Accessibility and weight:** `prefers-reduced-motion` replaces scrubbing with one still frame per chapter; narrow or coarse-pointer screens get a lighter scene (fewer pieces, no shadows, lower pixel ratio) and a portrait layout; without WebGL the page continues as text. Reusable pieces live in `src/components/cinematic/` for later dashboard and workflow redesigns; no existing page was restyled.
- **Not done:** no real photographs or model results, no performance budget measured on real devices (checked only in headless Chrome with software rendering). The signed-in shell links to `/overview` since D-031.

### D-031 — Frontend design system, shell redesign and the remaining Task 11 screens

**Proposed** · application · 2026-12-03
The whole frontend now uses one visual language with the Overview (D-030). No API, contract, schema or permission changed.

- **Design system:** tokens in `src/index.css` (graphite, concrete and mineral neutrals; one safety-amber accent for focus and the active item; status colours only for meaning; 2 px corners; a serif display face for page titles, the system sans for the interface, a monospace face for technical metadata). `StatusBadge` gives every lifecycle word one tone everywhere. Page primitives (`PageHeader` with eyebrow and description, `Section` with actions, `Facts`, `Filters`, `EmptyState` with an action) are shared by every page. System fonts only: no web fonts are downloaded.
- **Shell:** a dark sidebar grouped as Workspace, Records, Workflows, Material intelligence and Organisation, with the organisation switcher and role; a top bar with the organisation and account; a drawer below 64 rem; skip link. Nav visibility follows a fuller mirror of the backend matrix (`members.manage`, `review.submit`, `inventory.write` added); the backend still decides.
- **Boot screen** (removed by D-034): inline in `index.html`, so it paints before JavaScript. It shows only real steps (interface, session, 3D scene on `/overview`) and leaves as soon as nothing is pending: no percentage, no forced wait, nothing written to web storage, never on route changes. Slow and failed loads are explained, with a reload.
- **New screens (Task 11 remainder):** inspection photo gallery and viewer with prediction overlays (unreviewed, accepted, corrected, rejected and reviewer-added are told apart by text, line style and colour), model runs (start, cancel, retry, reconcile, polling), prediction review (accept, reject, correct; added detections; history); component inventory (hub, survey section, item page with evidence, confirm and withdraw); members and invitations (role change, revoke, invite); public invitation acceptance (`/invitations/accept`, token in the fragment); an operational dashboard built only from list endpoints (latest records, never totals). The placeholder page is gone.
- **Known API gaps, stated in the UI rather than faked:** no organisation-wide inventory or survey list (the hub walks project → building → survey); no taxonomy endpoint (categories are the mock taxonomy, badged); no combined latest result per photograph across runs; invitation links are never returned to the admin; no member reactivation; inventory items carry no `source`.
- **Heavy screens are lazy routes** (inspection detail, inventory, members, invitation acceptance), like `/overview`.
- **Playwright** (`@playwright/test`, dev dependency, Apache-2.0) runs the two Task 11 journeys in `frontend/e2e/`. They write data, so they refuse to start without `CORE_E2E_DISPOSABLE=yes` and are documented to run only against a `*_test` database (`e2e/README.md`). They use the installed Chrome; no browser download is part of the install.

### D-032 — Landing page rebuilt as a continuous scroll journey

**Proposed** · application · 2026-12-03
`/overview` (D-030) is rebuilt to the standard of a high-end scrollytelling site: one pinned, continuous camera journey down through the story (the tower at golden hour → storey-by-storey deconstruction → a close pass while the debris is scanned → a crane-up over the recovery yard). The reference site (seasgeosciences.com) could not be inspected directly: it sits behind a bot challenge, which was not bypassed. Only its public Awwwards listing was used (Three.js; a pre-loader; a homepage-long, scroll-driven camera descent).

- **Scene:** real geometry in metres. It includes Voronoi-fractured slabs (shards crack, then are lowered), I-section steel columns and beams, a concrete core, a glazed curtain wall with frames, formwork, props, rebar and scaffolding. It sits on a site with a tower crane, hoarding, cabins, a cantilevered scanning gantry and a recovery yard (aggregate bay, steel racks, timber stacks, glass stillages). Pieces move as a pure function of progress along crane-like arcs (never an explosion). Rendering is on demand, with MSAA, GTAO ambient occlusion, ACES output and a light grain and vignette on capable devices. Phones and coarse pointers get a lighter path (no HDRI, no post-processing, fewer storeys).
- **The scan is an illustration:** a structured-light stripe sweeps across the debris. Behind it, surfaces take their category tint, boundary rims and a 0.5 m grid. Five callouts, anchored to pieces in 3D, say "Proposed · awaiting review". A labelled panel states "Illustrative demonstration — staged geometry, not model output". No figures are shown.
- **New dependency:** `lenis` (MIT) for smooth scrolling, driven from `gsap.ticker`. It is the only smoothing layer, and it is off under reduced motion, which shows one still per chapter.
- **Assets** (2.3 MB, `frontend/public/scene/`): a CC0 HDRI and PBR textures from Poly Haven, listed in `public/scene/LICENSES.md`. **Fonts** (180 KB, `frontend/public/fonts/`): Fraunces and JetBrains Mono, OFL 1.1, self-hosted and used only by the landing page (`public/fonts/LICENSES.md`).
- **Loader** (removed by D-034): the boot screen in `index.html` showed real asset progress (files loaded / total from `THREE.LoadingManager`), then waits for shader compilation (`compileAsync`). It leaves when the first frame is ready, and a single camera move brings the visitor into the opening shot. There is no second loader.
- **Fallbacks:** without WebGL the page keeps its full text, with a blueprint drawing. Below 40 rem, the 3D callouts give way to the pipeline panel and a compact stream key.

### D-033 — Landing page: aerial arrival, a full construction site, whole-building collapse

**Proposed** · application · 2026-12-03 · supersedes the scene description in D-032

- **Journey:** nine chapters over about 19 screen heights: arrival from about 450 m above the city, the site, the building, demolition, debris, scanning, identification, recovery, and CORE with the workspace call to action. The lens goes from long (aerial) to wider (ground).
- **Environment:** a city road grid with lane markings and raised pavements. Blocks of buildings carry procedural facade textures, parapets and rooftop plant, rising to a downtown cluster. The site plan has hoarding and a gate with signage, site offices, container storage and a materials compound (rebar bundles, timber, plywood, cement pallets, concrete pipes). It also has exposed foundations, haul roads with tyre tracks and precast barriers. Plant: a tower crane, a mobile crane, an excavator, two tippers, a mixer and a concrete pump. Everything is procedural at real scale; no third-party models.
- **Demolition (replaces floor-by-floor removal):** the facade comes away first, scattered over the whole height. Then the whole structure sinks base-first, leans and folds inward as one mass. Pieces break away in the crush zone, together with rubble in three sizes, bent reinforcement, glass shards and broken timber. They build a debris mountain over the footprint. Soft dust billboards (excluded from ambient occlusion) rise and drift away. Everything is a pure function of progress, so it scrubs and reverses exactly.
- **Scan:** a translucent light sheet sweeps the mountain. It is still labelled as an illustration, without figures.
- **New textures:** `aerial_asphalt_01` and `gravelly_sand` (Poly Haven, CC0), listed in `public/scene/LICENSES.md`. Total scene assets: 2.9 MB.
- **Checked** in software-rendered Chrome at 1440 × 900, 1280 × 720, 768 × 1024 and 390 × 844, with reduced motion, reverse scrolling, WebGL unavailable and blocked assets. Not measured on real GPUs.

### D-034 — Landing page opening in the fog

**Superseded by D-035** · application · 2026-12-04
A new opening runs before the existing journey (D-033), which is unchanged:

- **Its own progress:** the opening uses its own scroll progress `o` (2.4 screen heights). At `o = 1` its camera is exactly the journey's first frame (`cameraAt(0)`, unit-tested), and every opening object is switched off.
- **What it shows:** dense fog and nothing else. There is no large CORE typography (the header wordmark stays), no slogan and no heading. The fog is procedural:
  - **The fog:** a full-screen layer of noise in two layers, the second warped by the first, so it rolls slowly with soft light and shade. It streams outward as the camera flies forward.
  - **Particles:** fine moisture and a little dust (3,600 on desktop, 1,400 on mobile) drift on the air and stream past the lens as the camera moves.

  There are no assets. Both layers are drawn as an overlay pass after the scene's output, so ambient occlusion and tone mapping do not alter them.

- **Layout:** the two actions sit on the right side of the screen, stacked.
- **The descent:** scrolling sends the camera forward and down. The fog thins, and the existing aerial city view takes over without a cut.
- **No branded loader:** the boot screen is removed (`index.html`, `boot.ts`, `BootWatcher`). The first paint is a still of the opening (`opening/poster.webp`, 11 KB) behind the canvas, so there is no dark flash. The 3D scene draws over it when it is ready. Scrolling and both actions work before then. Loading states inside the app are unchanged.
- **Rendering cost:** the fog's movement needs a continuous frame loop only while the opening is on screen. Everywhere else rendering stays on demand. Mobile uses fewer noise octaves and fewer particles.
- **Actions:** "Scroll to explore" (a button that scrolls to the journey) and "Open workspace" (a link to `/`, so the existing sign-in flow applies). Sign in stays in the header, on mobile too.
- **Fallbacks:** reduced motion shows the opening as a still, with no flight and no movement in the fog. Without WebGL, the poster is the opening and the existing blueprint drawing follows it.

### D-035 — Landing page opening: a descent from the sky

**Superseded** by D-039 · application · 2026-12-04
This replaces the fog opening (D-034). The journey that follows (D-033) is unchanged.

- **What it shows:** the existing city and site, from high above. There are no clouds, fog overlay, particles or extra objects. The camera starts about 760 m up, looking steeply down (46°) with the site near the middle of the frame. Over 2 screen heights of scrolling it descends onto the journey's first frame, `cameraAt(0)`, exactly (unit-tested).
  - **Path:** a monotone cubic, so the camera starts and ends at rest and never overshoots. Tests check that it always descends and turns under 6° per 1% of scroll.
  - **Lens:** the journey's own lens throughout.
  - **Haze:** the scene's fog thins in proportion to the camera's distance while it is higher, so the haze looks the same all the way down. It is exactly the journey's fog from the hand-over on.
- **Why the old opening showed a blue band:** its camera flew from about 1 km up, looking toward the horizon. The visible ground reached past the camera's far plane (2,600 m) and the edge of the ground plane (±3,240 m). Beyond both was `scene.background`, the HDRI sky, which three.js never fogs. It met the fully fogged, flat beige ground in a hard line. The dense fog overlay hid it until it thinned.
  - The new path always looks well below the horizon. A unit test samples the opening at four aspect ratios and checks that the frame's highest rays meet the ground within 2,200 m.
  - A browser sweep, forward and in reverse at 1440×900 and 390×844, found no blue or blank band.
- **Actions:** "Scroll to explore" leads, set large in the display face with a falling line beneath it. "Open workspace" is a small mono link in the corner (centred below on phones) and still goes to `/`. Sign in stays in the header.
- **Rendering cost:** the opening is static, so rendering is on demand throughout and there is no frame loop.
- **Fallbacks:**
  - The first paint and the no-WebGL opening are a still of the first frame (`opening/poster.webp`, 38 KB).
  - Reduced motion shows the two still states.

### D-036 — Landing page hero: a material specimen before the city

**Superseded** by D-039 · application · 2026-12-04
A new first screen comes before the descent from the sky (D-035). The descent and the journey (D-033) are unchanged. Their scroll positions are measured from the journey's own top, so the hero adds no offset. Browser frames of the city at o = 0.5 and at p = 0.1, 0.4 and 0.7 match the frames taken before this change.

- **The hero:** a sheet of warm paper (`#f1eee8`) the height of the viewport, in normal flow above the fixed city. It has three parts:
  - **Left:** the CORE wordmark (the existing mark with mono lettering, not a heading), "Construction Material Intelligence and Recovery", and one sentence: "Understanding buildings as materials, before demolition and beyond."
  - **Right:** a 3D specimen.
  - **Foot:** the two actions.
- **The specimen:** a section through a building, assembled on four steel rods over a blackened plinth. From the bottom up:
  - cast concrete, sawn to show its aggregate, with the reinforcement cut proud
  - three courses of brick in running bond on mortar
  - two weathered universal beams
  - six reclaimed timber boards
  - three panes of recovered glass

  It uses its own three.js renderer (`hero/createSpecimen.ts`, a 7 kB lazy chunk) and shares no state with the city.
  - **Assets:** it reuses the city's CC0 textures. The rust is drawn in code, so there are no new assets or licences.
  - **Light:** a studio environment, and soft shadows caught on a transparent ground.

- **Motion:** the layers settle onto each other on arrival and turn slowly while on screen. As the hero scrolls away, the layers part and the specimen recedes (scaled to stay inside its frame, unit-tested). The text lifts away, then the sheet's lower edge passes up over the city, which is already drawn at its first frame beneath it. No frame of a forward or reverse sweep at four viewports had a blue or blank area.
- **Rendering cost:** rendered on demand. The slow turn runs only while the specimen is in view and the tab is visible.
- **Actions:**
  - "Scroll to explore the city" leads: a dial with a travelling arrow and a large mono label. It scrolls to the top of the city through the smooth scroller. Native smooth scrolling was being overridden by the smooth scroller, so the chapter rail now goes through it too.
  - "Open workspace" is a bordered button linking to `/`, so the existing sign-in flow applies.
  - Sign in stays in the header. Over the paper, the header reads in dark ink, its gradient fades out, and the wordmark is left to the hero.
- **What it replaces:** D-035's overlay actions over the city, since the hero now carries them.
- **Fallbacks:**
  - Reduced motion shows the specimen still, with no arrival, turn, parallax or parting.
  - Without WebGL, the specimen is shown as an isometric line drawing.

### D-037 — A livelier site and city around the unchanged journey

**Proposed** · application · 2026-12-04
The tower, the city layout, the crane, the camera path, scroll progression, demolition, debris, scanning and recovery are unchanged. Everything below is added around them.

- **Planting (`scene/greenery.ts`):**
  - Street trees on the pavements, kept clear of the crossings and thinning with distance.
  - Lawns round about a quarter of the buildings, grass verges on some street edges, and pocket parks in the open lots.
  - It follows the plan `buildCity` already had. The plan is recorded without drawing from the layout's random sequence, so no building moves.
  - Trees are instanced: about 221k triangles on desktop and 47k on mobile. Only trees near the site cast shadows, and those get finer canopies.
- **Netting:**
  - Green debris netting is tied to the fenced boundaries. It bellies between posts, sags at the top and falls into soft folds.
  - A four-sided band wraps the scaffold round the tower's three unfinished storeys. It fades out at p 0.25–0.275, before the strip-out.
- **Materials, in working zones:**
  - Block bays of crushed concrete, sand and topsoil, and stockpiles in the north-east.
  - Concrete blocks, cement, pallets, formwork, another pipe stack and rebar.
  - Mud and compacted-soil patches, and more tyre tracks.
  - All built in code from the existing CC0 textures, so there are no new assets.
- **Activity:**
  - A mixer drives toward the concrete pump with its drum turning, and a tipper carts toward the stockpiles. Both routes run behind the tower from every camera position.
  - Their motion is a function of scroll progress, so rendering stays on demand. They rest when the page does, are still with reduced motion, and match exactly when scrolling back.
  - A unit test keeps both inside the site, in their lanes, clear of nearby props and apart.
- **Grade:**
  - A moderate lift in saturation (×1.16) and contrast (×1.07) in the existing grain pass. Mobile now runs a light post chain (no ambient occlusion) so it gets the same grade.
  - The haze is a little thinner (0.00105 → 0.00094) and less beige.
  - Slightly more sun and sky light.

### D-038 — Landing page scene: ground surfaces that never overlap

**Proposed** · application · 2026-12-04
The roads, junctions, kerbs and site surfaces flickered, mostly in the aerial opening. The cause was geometry and depth precision, not materials. The fix corrects both. It adds no depth offsets and does not turn off depth testing anywhere.

- **Causes found:**
  - The two road directions were full-length strips 5 mm apart, so every junction had two surfaces fighting.
  - Lane markings were strips 1.5 cm above the road, running through the junctions.
  - Pavements were full-length boxes crossing each other at junctions, with tops 1 mm apart.
  - The ground was one plane 3 cm under everything.
  - On the site, the three haul roads overlapped 1 mm apart, and the decals were stacked 1 mm apart with polygon offsets.
  - The camera's near plane was fixed at 0.5 m. From the opening's 760 m altitude that left about 8 cm of depth resolution at the ground.
- **City (`scene/city.ts`):** the ground plan now tiles the plane once, all at y = 0:
  - road segments between junctions, and the junction squares
  - a kerbed pavement ring round each block, made of four boxes that don't share a face
  - the ground inside each block, and the open land beyond the grid
  - The site's block is left to the site.
- **Lane markings:** the road material (`roadway`, `scene/envMaterials.ts`) paints the dashed centre line and the edge lines from a per-vertex lane coordinate. They are anti-aliased by pixel coverage, so they fade with distance instead of shimmering. The marking strips and their material are gone.
- **Planting:** lawns, verges and parks are low turf slabs, and park paths stand slightly above the lawn. Verges fill the setback without overlapping each other. The grass's polygon offset is gone.
- **Site (`scene/site.ts`):**
  - Gravel lies at 0. The concrete hardstanding (3 cm) and the asphalt roads (5.5 cm) are slabs standing on it. Within a layer nothing overlaps: the roads are butt-jointed and the yard stops at the east road.
  - Each mud patch, soil patch and tyre track lies 2 cm above the highest surface under it, so the trucks on gravel don't sink into their own tracks.
  - Ground paint is drawn first among the transparent things, before dust, netting and the scan's light sheet. It draws in a fixed order, not sorted per frame, so where two pieces cross they can't swap.
  - A unit test pins the layer heights and keeps both truck routes on bare gravel.
  - The boundary stands 35 cm inside the block, so fence feet and hoarding posts rest on the site rather than overhang the road. The open gate wing, which stood on the road, is swung back inside against the hoarding.
- **Camera (`scene/createScene.ts`):** the near plane follows the camera's height (4 %, between 0.5 and 30 m). Ambient occlusion reads the near plane on every frame.
- The layout, the buildings, the crane, the camera path, scroll progression, demolition, debris, scanning and recovery are unchanged.

### D-039 — Landing page opens on the story's first frame, in clear air

**Proposed** · application · 2026-12-04
This replaces the material specimen hero (D-036) and the descent from the sky (D-035). The page now opens on the journey's own first frame (D-033): the city from the air, with the site at its centre and the Arrival chapter, "Every city is a stock of materials.", over it. The story starts there, and the journey after it is unchanged.

- **Removed:**
  - the hero section, its specimen and its code (`overview/hero/`)
  - the descent from the sky: its camera path, scroll span and the states that hid the story during it
  - The hero's textures were shared with the city, so no assets were removed. The opening poster that D-035 refers to was never added (it returned a 404), and its CSS reference is gone.
- **No haze over the city from the air:** the scene's fog is off at the first frame and gathers over p 0.02–0.2 as the camera comes down to the site, where it only softens the far horizon. Close views are unchanged.
  - With nothing to hide it, the first frames must never reach the edge of the world. A unit test checks four aspect ratios: the frame's highest rays meet the ground within 2,200 m, inside the ground (±3,240 m) and the far plane (2,600 m).
  - Phones now build every block of the city, not just those within 420 m, and trees reach 420 m instead of 300 m. The haze used to hide the empty blocks beyond. The buildings are merged plain geometry, so the cost is small.
- **Reload:** the page sets `history.scrollRestoration` to manual and scrolls to the top on mount, so a reload always opens on the first frame. It restores the browser's setting on leaving.
- **First paint:** there is no loader. Until WebGL has drawn, the stage shows its dark gradient with the Arrival text, then the scene fades in over 0.7 s (instantly with reduced motion).
- **Checked in a browser:**
  - At 1440×900, the first frame matches the reference screenshot, and again after reloading from deep in the story. All nine chapters scroll forward and back.
  - At 390×844, the first frame and a reload were checked.

### D-040 — Workspace redesign: the landing page's night, a floating dock and a figures dashboard

**Proposed** · application · 2026-12-04 · amends D-031 (design system, shell, dashboard)
The signed-in workspace now shares the landing page's colours and mood. The layout borrows the vocabulary of a sales dashboard the team liked: glass panes, solid coloured tiles, a gauge, weekly columns with a travelling highlight, a heatmap, a donut and count-up figures. Everything is rebuilt in the existing stack. No API, contract, schema or permission changed.

- **No new framework.** Not added: Tailwind, shadcn/ui, `motion` or `lucide-react`.
  - Styling stays in CSS Modules.
  - Animation is CSS plus a small `requestAnimationFrame` count-up, which honours reduced motion itself.
  - Icons are inline SVG (`src/app/icons.tsx`).
  - No code was copied from the reference.
- **Tokens (`src/index.css`) are dark for the whole app:**
  - graphite ground `#0e1012`, warm ink `#f2efe8`, and amber `#d99a2b` as the only accent
  - glass surface tokens (`--colour-glass*`, `--colour-rim`, `--colour-well`)
  - 12 px and 22 px corners, and pill buttons and badges
  - status colours with dark-ground variants; the mock marker keeps its yellow
  - Hard-coded light colours in the shared components and the review styles were moved onto tokens.
  - Other pages keep their layouts; they only took the new colours.
- **Fonts:** the landing page's self-hosted, OFL-licensed faces (Fraunces for page titles, JetBrains Mono for labels) now load for the whole app from `src/fonts.css`. This replaces D-031's "system fonts only".
- **Shell:**
  - **Top bar:** the CORE mark, which leads to `/overview` as "CORE home", then the organisation switcher with the role, then the account menu.
  - **Navigation:** a floating dock, a pill at the left edge on wide screens and a bar along the bottom below 64 rem. It replaces the sidebar and the drawer.
  - **Dock items:** each is an icon link named by its label, with a hover or focus tooltip that also shows the hint.
  - **Story link:** "The CORE story" sits in the dock, outside the organisation's navigation.
  - **Kept:** role filtering, `aria-current`, related-section highlighting and the skip link.
- **Dashboard data stays honest.** It reads list endpoints only, one page of at most 200 rows per figure.
  - **Counts:**
    - A page with a next cursor is shown as "200+". This amends D-031's "never totals": these are lower bounds, labelled as such.
    - The panels still list the five newest rows.
  - **Acceptance rate:** accepted ÷ (accepted + rejected). It is shown only when both counts are exact; otherwise the page says why it is missing.
  - **Origin split:** three `origin_kind` filtered counts. The ring is drawn only when all three are exact.
  - **Weekly columns and the arrival heatmap:**
    - Built from loads by date received over the last 12 weeks.
    - The list is walked back by cursor, up to five pages, until a load created before the window. A load received in the window was created in it, so the walk ends with nothing missing.
    - If the page cap is reached first, the weeks it did not cover are dashed and labelled "may be more".
  - **Nothing invented:** no deltas, forecasts or "live" figures. Model runs keep the MOCK DATA marker.
- **Chart colours:** the origin palette (`#c98a1f`, `#4f8fd0`, `#c35f9a`) passed the dataviz palette validator on the dark surface. Magnitude uses amber as its single hue.
- **Checked:**
  - 149 frontend tests pass, including new tests for capped counts, the acceptance rate, origins and the weekly chart.
  - Signed in as the QA organisation at 1440×900, 1280×720 and 390×844: the dashboard, Sites, Incoming loads and Inspections, with no horizontal overflow and no API errors.

### D-041 — Workspace in Corbel's style: pastel glass, ink tabs and a tools dock

**Proposed** · application · 2026-12-04 · supersedes D-040's palette, navigation, icon and font choices (its data-honesty rules stand)
The team asked for the workspace to match the "Corbel" sales dashboard they shared: the same style and the same colour scheme. Its look is rebuilt in the existing stack, on CORE's real data. The shared component itself was not added: it is a complete demo shop with invented orders, revenue and customers, plus "full template" upsell pages. Putting it inside CORE would break the rule that invented data is never shown as real. No API, contract, schema or permission changed.

- **One new dependency: `lucide-react`**, for Corbel's icon set (the dock, the tab chevron, the dashboard's small icons). Not added: Tailwind, shadcn/ui or `motion`. Styling stays in CSS Modules; the motion (rising title, travelling tab pill, landing cards, bar lens, ring and arc draws) is CSS. `src/app/icons.tsx` is removed.
- **Tokens (`src/app/workspace.css`):** Corbel's own values, under `:root[data-ws]`, for four palettes (Pastel, the default, then Mono, Ocean and Sage), each in light and dark. The app's existing `--colour-*` names are mapped onto them, so every page follows the palette without its own edits.
  - The Shell marks `<html>` with `data-ws`, `data-theme` and `data-palette` while it is mounted, and clears them when it unmounts. The landing page, login and status screens keep D-040's dark tokens.
  - Theme and palette are chosen in the dock and kept in `localStorage` on this device. The workspace opens in Pastel, light.
- **Font:** Urbanist, self-hosted and OFL-licensed (`public/fonts/urbanist-latin.woff2`, listed in `LICENSES.md`), for everything in the workspace. Fraunces and JetBrains Mono stay on the landing page and login. In the workspace, labels, table headers, breadcrumbs and badges are sentence case, with no uppercase or letter-spacing.
- **Shell:**
  - **Top bar:** the CORE mark in an ink square, which leads to `/overview` as "CORE home", beside the organisation switcher and a line with the organisation type and role. In the centre are the ink tabs; on the right is the account, as an initials chip named by the person's name.
  - **Tabs:** the organisation's navigation, still role-filtered and still marked with `aria-current`. One dark pill travels behind the current tab, its two edges moving on their own (registered `@property` lengths with separate transitions). Between 64 rem and 75 rem, Inventory and Members fold into a More menu. Below 64 rem the row sits under the bar and scrolls sideways.
  - **Dock:** the tools, outside the navigation: "The CORE story", Colour (a palette picker) and the theme switch. It sits at the left edge on wide screens and along the bottom on phones.
- **Dashboard:**
  - **Head:** the organisation's name rises in, beside a mint chip with today's date. It is a date only, not a "live" figure.
  - **Tiles:** four, in sky, mint, lemon and coral.
  - **Gauge:** the acceptance rate, in the ocean card.
  - **Weekly columns:** hatched, with one solid lens that travels, a dashed average, and an ink tooltip.
  - **Heatmap:** the palette's heat ramp.
  - **Donut:** gapped segments, with a total above the legend.
- **Chart colours:** Corbel's own categorical slots failed the dataviz validator in every palette, because two blues and a green are too close to tell three groups apart. The origin donut therefore uses `--cb-series-1..3` instead: `#2f7fc4`, `#c9781e` and `#b44d9c` in light, and D-040's `#4f8fd0`, `#c98a1f` and `#c35f9a` in dark. Both sets pass all six checks. They are the same in every palette, so a group keeps its colour when the palette changes.
- **Checked:**
  - 150 frontend tests pass, including a new one for theme and palette switching, persistence, and handing `<html>` back on leaving.
  - Signed in as the QA organisation at 1440, 1280, 1100 and 390 wide, light and dark: the dashboard, Incoming loads and an inspection, with no horizontal overflow and no API errors.

### D-042 — CVAT Community v2.84.0 as the local field-annotation tool
**Proposed** · AI and data · 2026-12-03
Renumbered from D-030 on 2026-12-05 (first recorded locally before pulling): `origin/main` had used D-030 to D-041 for application decisions. Only decision numbers changed, including cross-references; status is unchanged. This note replaces the original numbering note, which placed the entry after the then-latest number and said to renumber if `origin/main` took it.
Field-pilot photographs are annotated in a self-hosted CVAT Community v2.84.0 (MIT) bound to `127.0.0.1`. Its container image digests are recorded. Photographs reach CVAT only as metadata-stripped staging copies. Exports are converted by `datasets/tools/field/import_cvat.py` into `field-annotation-0.2`. That format adds per-region `z_order` layers and submission provenance to 0.1, and 0.1 files stay valid. CVAT is a tool used by the AI and data workstream. It is not part of the application, and nothing in `contracts/` changes. Label Studio Community was assessed and not chosen. The reasons are in `docs/03-ai-and-data/ANNOTATION_PLATFORM_DECISION.md`. Changing the CVAT version needs a new entry, because the importer checks exports against the pinned version and label configuration.

### D-043 — Training-readiness gate for web-sourced images
**Proposed** · AI and data · 2026-12-04
Renumbered from D-031 on 2026-12-05 (first recorded locally before pulling): `origin/main` had used D-030 to D-041 for application decisions. Only decision numbers changed, including cross-references; status is unchanged. This note replaces the original numbering note, which placed the entry after the then-latest number and said to renumber if `origin/main` took it.
Web-sourced images enter training only through `datasets/tools/web_acquisition/training_readiness.py`. Beyond the human approval gate it requires, per image, a person's source-page licence check and privacy decision, verified labels or a verified mask, a recorded source group and a train/val assignment with no leakage. Segmentation masks use a provisional `web-segmentation-0.1` sidecar with the `mask-classes-0.1` class table. Component detection stays closed until a component taxonomy exists. The `rev-AI` reviewer prefix is reserved for machine output, which both gates refuse. The field annotation pipeline and `contracts/` do not change. Formats: `docs/03-ai-and-data/TRAINING_READINESS_AUDIT.md`.

### D-044 — Frozen, manifest-driven training snapshots
**Proposed** · AI and data · 2026-12-04
Renumbered from D-032 on 2026-12-05 (first recorded locally before pulling): `origin/main` had used D-030 to D-041 for application decisions. Only decision numbers changed, including cross-references; status is unchanged. This note replaces the original numbering note, which placed the entry after the then-latest number and said to renumber if `origin/main` took it.
Training data is frozen under `$CORE_DATA_ROOT/datasets/<name>_v<N>/` as byte-for-byte copies of train and validation files with manifests, taxonomy, provenance and `checksums.sha256`. Test data is never part of a snapshot. The snapshot ID hashes the data files, a snapshot with a blocking finding is named `-candidate`, and nothing is overwritten: a data change means a new version. Loaders and runners verify checksums before use. The first is `CORE_CDW_SEGMENTATION_v1.0` (CDW-Seg v1 only, E2 split); it reuses E2's preprocessing, targets and runner unchanged. Tools: `ml/segdata/`, `scripts/ai/build_cdw_snapshot.py`.

### D-045 — User adoption of AI screening as visual approval only
**Proposed** · AI and data · 2026-12-04
Renumbered from D-033 on 2026-12-05 (first recorded locally before pulling): `origin/main` had used D-030 to D-041 for application decisions. Only decision numbers changed, including cross-references; status is unchanged. This note replaces the original numbering note, which placed the entry after the then-latest number and said to renumber if `origin/main` took it.
The project owner may adopt AI screening *accepts* as visually approved candidates through a separate, hash-bound record under `human-review/v0.2/adoptions/`. It is not a human review: it never enters `human_review.csv`, `flag_clearances.csv` or `approved/`, and `approve` still refuses AI rows. The readiness gate (D-043) accepts it in place of the visual approval only, and reports it separately. Source-page licence check, privacy decision, verified labels or mask, split and leakage checks are unchanged. Rejected, unsure, pending, flagged, quarantined and privacy-noted images cannot be adopted. A revocation row, or a person's later reject or unsure through `approve`, withdraws an adoption. Web images use their own CVAT project and importer, not the field pipeline.

### D-046 — Local E2 research-baseline inference service and contract 1.0-draft.2
**Proposed** · AI and data, shared · 2026-12-05
The first real model behind the inference seam is the packaged E2 seed-123 head on the pinned DINOv2-S backbone (`core-seg-e2-seed123-repro` `v1.0`), a research baseline for incoming-load material segmentation only. It is served by a local FastAPI process (`ml/serving/`, `127.0.0.1`, CPU, one request at a time) implementing the existing submit/poll shape of API_CONTRACTS §4. The contract moves to `1.0-draft.2`, with schemas, taxonomy `core-materials-cdwseg` `0.1`, the model declaration and examples in `contracts/inference/v1/`: region `confidence` is optional (the softmax is uncalibrated, so none is sent) and region masks may be `png_base64` at the rendition size. The application gains an `http` adapter next to the mock, which stays the default. Media is fetched only from configured storage origins through signed URLs. Composition fractions are shares of the pixels classed as a material, excluding the container; region `area_fraction` is a share of the whole image. D-020 and D-021 are not decided by this entry. Pre-demolition component detection has no real model and is refused in `http` mode rather than mocked.

### D-047 — Public self-registration with automatic organisation creation

**Accepted** · shared · 2026-12-06 · approved by Anika (approval evidence: joint review and approval of the Phase A2.1 public self-registration architecture and implementation plan)

**Amends D-023** ("no self-service sign-up / CLI-only organisation creation") and formally supersedes the Phase 1.1 no-self-registration restriction across `AUTH_AND_ACCESS_CONTROL.md` §4, `README.md`, `backend/README.md` and `docs/04-development/LOCAL_SETUP.md`, while preserving **D-011** (organisation-scoped tenancy, composite foreign keys, forced RLS, `core_app`), **D-012** (`HttpOnly` session cookies and CSRF protection, with no browser-stored JWTs and no external identity provider such as Firebase, Auth0 or Clerk), **D-023**'s security controls, and strictly **invitation-only** joining of existing organisations.

- **Why:** Public evaluation requires an external evaluator opening the deployed URL (with no pre-created credentials, email inbox or invitation token) to register an account, receive an organisation and enter an authenticated CORE session independently, without weakening tenant isolation or authentication.
- **Configuration switch (`PUBLIC_REGISTRATION_ENABLED`):** Defaults to `false` in application configuration (`Settings.public_registration_enabled = False`) so public self-registration is fail-closed unless explicitly enabled. Enabled via environment variables (`PUBLIC_REGISTRATION_ENABLED=true`) for local development (`infrastructure/.env.example` / `infrastructure/.env`) and competition deployment, and disabled without any code change by setting `PUBLIC_REGISTRATION_ENABLED=false` (returning `404` on `POST /api/v1/auth/register` and hiding self-registration CTAs).
- **Public registration flow (`POST /api/v1/auth/register`):** Executed under the restricted `core_app` role (`NOBYPASSRLS`). Accepts `full_name`, `email`, `password` (12–1024 characters, non-whitespace-only), `organization_name` and optional `organization_kind` (`recovery_facility` default, `contractor`, `developer`, `other`). After rate-limit checks and Argon2id hashing outside the transaction, a single `tenant_session` transaction creates the `user`, a new `organization` (with a collision-safe derived `slug`), an active `org_admin` `membership` (`invited_by = NULL`), `audit_event`, `session` and `auth_event`, returning `201` with `SessionResponse` and `HttpOnly` session + CSRF cookies. Failed registration rolls back completely.
- **Duplicate and invited-only addresses (enumeration trade-off):** Existing accounts and pending invitation placeholders (`password_hash IS NULL`) are never overwritten, logged into or attached during self-registration—preventing pending-invitation account takeover without the original invitation token. Duplicate registrations return HTTP `409` with the neutral message `"Registration could not be completed. If you already have an account, please sign in."` and retain rate limiting. *Trade-off:* returning HTTP `409` instead of `201` can still reveal account existence via HTTP status-code differences; a generic `200`/`202` ("check your email") response was evaluated and rejected for evaluation mode because an evaluator with no email inbox must receive an immediate authenticated session on `201`, whereas any non-success status code still differs from `201`.
- **Public routes:** Unauthenticated `/` renders `OverviewPage` with prominent **Create Account** (`/register`) and **Sign In** (`/login`) actions; authenticated `/` redirects to the user's organisation dashboard (`/orgs/{org_id}`). `/dashboard` resolves to the active organisation's dashboard; `/logout` signs out cleanly.
- **Email-verification trade-off:** Mandatory email verification, OTP, external OAuth, invitation codes and CAPTCHAs are omitted for competition evaluation so automated/browser evaluators without an inbox can complete onboarding. Before general production launch, add `email_verified_at` verification, restrict unverified organisations from inviting members, exporting training data or issuing passports, and keep `PUBLIC_REGISTRATION_ENABLED` false unless explicitly required with abuse controls.
- **Reverse proxy, database & CLI preservation:** `TRUSTED_PROXY_CIDRS` stays configurable and defaults to empty (trusting no forwarded-proxy headers until a hosting provider is selected). Existing `core_app` privileges and `FORCE ROW LEVEL SECURITY` policies remain untouched; migration `0009` extends only the `auth_event_event_check` and `auth_throttle_scope_check` constraints verified against migration `0008`. `app.admin.bootstrap` and `app.admin.create_organization` remain independent CLI tools and never run at application startup. Runtime baselines remain Python 3.14 (`D-006`), PostgreSQL 18 (`D-008`) and the repository's Node.js/pnpm baseline (`D-007`).

### D-048 — After-demolition-only MVP focus (Before-demolition deferred to Phase 4+)

**Accepted** · shared · 2026-12-06

CORE's initial product and active MVP focus exclusively on **After-demolition (`incoming_load` / `after_demolition`)** construction and demolition material identification, segmentation, human review, and recovery intelligence behind Anika's validated baseline model `core-seg-e2-seed123-repro v1.0` (`D-046`).

- **Why:** The active real ML service supports incoming demolition debris segmentation (`incoming_load_materials`) only. Offering unfinished Before-demolition (`pre_demolition`) component-detection workflows in the MVP UI or backend APIs misleads users and triggers unsupported `422` runs.
- **Active workflow removal:** Active user-facing entry points for Before-demolition (dashboard workflow card, `/start` inspection-type toggle, projects guided-start CTA, primary `Inventory` navigation item, building new-survey creation UI, survey new-inspection creation UI, pre-demolition media uploads, and `Start AI analysis` actions) are removed. Backend endpoints reject attempts to create new `before_demolition` guided inspections, new `pre_demolition_survey` records (`POST /buildings/{id}/surveys`), new `pre_demolition` survey inspections (`POST /surveys/{id}/inspections`), new `pre_demolition` model runs under both `mock` and `http` adapters (`POST /model-runs`), worker `pre_demolition_components` execution, and new `pre_demolition` reviewer detections (`POST /media/{id}/reviews`) with HTTP `422` (`ValidationFailed`).
- **Historical database & contract preservation:** Existing `pre_demolition_survey`, `pre_demolition` `inspection`, `component_inventory_item`, `model_run`, `prediction`, and `human_review` rows, applied Alembic migrations (`0001`–`0012`), forced RLS policies, and audit trails are preserved untouched without destructive migrations. Historical records remain readable without application errors. Shared contract definitions in `contracts/inference/v1/` (which already declare `incoming_load` only in `models.json`) and Anika's `ml/` code are untouched pending future joint contract action; obsolete `pre_demolition_components` examples in `contracts/proposals/inference-draft/` remain documented as deferred pre-demolition scope.
- **Roadmap deferral:** Pre-demolition building surveys and reusable component detection/inventory move out of the active MVP scope (`D-017`) to deferred future roadmap extensions (Phase 4+).

### D-049 — Remove the 3D overview; sign-in lands on the dashboard

**Accepted** · shared · 2026-12-07

**Supersedes** the `/overview` route described in D-030, D-037, D-038 and D-039, and amends the public-route paragraph of D-047.

- **What changed:** the scroll-driven 3D overview page is removed, with its code, its scene assets (`public/scene/`), the wordmark footer used only by it, its strings, and the `three`, `gsap` and `lenis` dependencies. `/` sends a signed-in user to their organisation dashboard and a signed-out visitor to `/login`, which links to `/register` while public registration is enabled. After sign-in the user lands on the dashboard.
- **Why:** the product is a data-heavy workspace; the dashboard is where its value is. The overview added about 4,900 lines, three runtime dependencies and 2 MB of assets that every deployment and test run had to carry, and the WebGL canvas could not be audited for contrast.
- **Kept:** the colour and theme dock, the workspace design (D-040 and later), and every API and contract.
- **Consequence:** the earlier decisions above remain in the log as history; their `/overview` route no longer exists.

### D-050 — The model service is the only source of predictions; the trained head is committed

**Accepted** · shared · 2026-12-07

**Supersedes** D-027 (the labelled mock inference adapter) and the "mock AI output must be labelled" rule of D-005. The earlier entries remain in the log as history.

- **What changed:** the mock adapter and its fixtures are removed from the application. The worker always calls the model service at `INFERENCE_URL`; every run is stored with `adapter = "http"` and every run and prediction with `source = "live"`. Migration `0013` replaces the checks that allowed `mock` (added `NOT VALID`, so rows an old development database may hold are not rewritten). The interface no longer has a MOCK DATA badge.
- **Why:** the model is real and its weights exist. A separate path that returned hand-written results was only ever a stand-in, and keeping it beside the real one invited results being mistaken for model output.
- **Tests:** a deterministic double, `FakeInferenceClient` (`backend/tests/support/`), lets the backend tests run without PyTorch. It is not importable from `app/` and is never started by the application.
- **Model files:** the trained linear head (`head.safetensors`, 14,012 bytes), `model.json` and `SHA256SUMS` are in `ml/model/core-seg-e2-seed123-repro-v1.0/`, marked `-text` in `.gitattributes` so their bytes and hashes survive any checkout. The 88 MB DINOv2-S backbone stays out of Git: `python -m serving` fetches it from its pinned revision at start-up and verifies its SHA-256.
- **Inventory categories:** the manual component category list (previously the "mock taxonomy") is renamed `component-categories` / `1`. It is a list a person picks from, not model output.
- **Consequence:** a deployment needs the model service (PyTorch, about 88 MB of weights, enough memory) or analyses fail with a clear error; there is no fallback that fabricates results.


### D-051 — The model service can run on ONNX Runtime, answered synchronously, for serverless hosting

**Proposed** · shared · 2026-12-07

- **What:** `ml/serving` gains a second runtime. `serving.onnx_model.OnnxPredictor` runs the same frozen DINOv2-S backbone and linear head from one exported `model.onnx` (about 88 MB) on ONNX Runtime with NumPy pre- and post-processing and no PyTorch. `serving.serverless` is an ASGI `app` for hosts where nothing outlives a response; its `Engine(synchronous=True)` answers `POST /v1/inferences` with the contract's `200` and the finished result, keeps no queue, worker or state, and `GET` returns `404`, which the application already answers by resubmitting. The contract is unchanged.
- **Why:** the free hosts that fit this project do not run a container with 2 GB of memory, but a serverless function can hold ONNX Runtime and the 88 MB model.
- **Evidence:** `python -m serving.export_onnx` builds the file and records its SHA-256 and the head it came from in `ml/model/<package>/onnx.json`; the loader refuses a file that does not match. On the three e2e photographs the ONNX masks agree with the PyTorch masks on more than 99.5% of pixels (`ml/tests/test_onnx_model.py`); the logits differ by at most 0.0002 on a 960 x 720 photograph. The upsampling is checked against torch's bilinear interpolation on random logits.
- **Not committed:** `model.onnx` (over the 10 MB repository limit; `*.onnx` is ignored). It is built by the export command and deployed with the function.
- **Consequence:** the PyTorch service (`python -m serving`) remains the reference and the default for local use and CI. The ONNX path is the deployment runtime and must pass the agreement test whenever the model package changes.


### D-052 — The database can be a managed PostgreSQL without a superuser, before version 18

**Proposed** · shared · 2026-12-07

Amends D-008 (PostgreSQL 18): 18 stays the reference and what CI and local development run; 17 is also supported.

- **What:** (1) `python -m app.admin.bootstrap` accepts a superuser **or** a role with `CREATEROLE` and `BYPASSRLS` (what a managed host's admin role is, for example Supabase's `postgres`). It then also makes that role a member of the three CORE roles so it can hand the schema over, and it leaves out the `NOSUPERUSER`, `NOREPLICATION` and (without `CREATEDB`) `NOCREATEDB` keywords a non-superuser may not name; a pre-existing superuser or replication role is refused. A non-superuser bootstrap also does not revoke PUBLIC's `CONNECT` on the database or `CREATE` on `public`, because the managed host's own services (Supabase Storage and Auth) depend on them; it still grants `CONNECT` to the two login roles. An existing role's password is left alone as before. (2) The migration runner defines `core.uuidv7()` before the revisions run: a forwarder to the built-in on PostgreSQL 18, an equivalent SQL function on 17. The three job-claim functions call `core.uuidv7()`; column defaults still say `uuidv7()`. On a server before 18, `core` follows `pg_catalog` on the runner's `search_path`.
- **Why:** the free hosts that can run the application offer PostgreSQL 17 and no superuser. The roles, RLS and grants are unchanged.
- **Evidence:** the migration, bootstrap, worker, queue and RLS tests, and the rest of the backend suite, pass on PostgreSQL 17.12 and on 18.7; new tests cover the non-superuser path and refusing a role without `BYPASSRLS`. The bootstrap was also run against a PostgreSQL 17 server as a non-superuser with `CREATEROLE`, `CREATEDB` and `BYPASSRLS`, twice (idempotent), then migrated to head.
- **Consequence:** `core.uuidv7()` is created by the runner rather than a revision, so it remains after a downgrade to base.


### D-053 — The dashboard reads one summary endpoint with exact counts

**Proposed** · shared · 2026-12-07

**Supersedes** the "dashboard reads existing list endpoints only" rule of D-031 and D-040. The earlier entries remain in the log as history.

- **What:** `GET /api/v1/orgs/{org_id}/dashboard?tz=<IANA zone>` returns, for the caller's organisation, exact counts of loads by status and by declared origin, inspections by status and projects by status, plus loads received per local week (12 weeks), a part-of-day by weekday grid of those loads, and the count received in the last 28 days. It runs two SQL statements inside a tenant session (so row-level security applies), answers `Cache-Control: private, max-age=15`, and needs `org.read`. The zone is checked against a strict name pattern (422 otherwise); old aliases browsers still report (`Asia/Calcutta`) map to current names, and a well-formed name the database lacks is counted in UTC and reported as such. Migration `0014` adds `(organization_id, status)`, `(organization_id, origin_kind)` and `(organization_id, received_at)` indexes for these counts and for the list filters.
- **Why:** the dashboard used to page through up to sixteen list requests (some of 200 rows, the weekly chart up to 1,000 loads) and count the rows in the browser, and still showed "200+" instead of exact numbers. Each response also re-rendered the page. One request is faster on the network, on the database and in the browser, and every figure is now exact.
- **Kept:** the panels still read the list endpoints, now five rows each. No figure is estimated or invented (D-040).
- **Tests:** `backend/tests/integration/test_dashboard_api.py` (exact counts, time zones and aliases, tenant isolation, input checks, authentication); the dashboard's frontend tests read the summary through the fake backend.


### D-054 — The model service can require a shared secret

**Proposed** · shared · 2026-12-07

Amends the transport of `contracts/inference/v1`; the request and result documents are unchanged.

- **What:** when `CORE_INFERENCE_TOKEN` is set on the model service, `POST /v1/inferences`, `GET /v1/inferences/{id}` and `GET /v1/models` need `Authorization: Bearer <token>` (compared in constant time; `401` with `WWW-Authenticate: Bearer` otherwise). `/v1/health` stays open for the host's probes. The API sends `INFERENCE_API_TOKEN` when it is set. `INFERENCE_TIMEOUT_S` (default 60 s) bounds one call, so a serverless cold start is not mistaken for an outage.
- **Why:** the hosted model is a public URL. The media-origin allowlist already stops it fetching from anywhere but CORE's bucket, but anyone could still spend its compute. With the token, only CORE's API can.
- **Rollout:** set the token on the model service and the API in the same change window; with neither set, behaviour is as before.
- **Tests:** `ml/tests/test_serving.py` (wrong, missing or malformed tokens are refused; health stays open) and `backend/tests/unit/test_live_contract.py` (the client sends the token only when configured, with the configured timeout).


### D-055 — `GET /auth/session` answers 200 for signed-out visitors

**Proposed** · shared · 2026-12-07

- **What:** `GET /api/v1/auth/session` returns the same body as `/auth/me` for a signed-in user and `null` otherwise, always with status 200 and `Cache-Control: no-store`. An unknown or expired session cookie reads as `null`. The frontend's session check uses it; `/auth/me` is unchanged and still answers 401 without a session.
- **Why:** every first visit to a public page asked `/auth/me` and logged a failed request (401) in the browser console, which tools and reviewers read as an error. Not being signed in is an expected state, not a failure.
- **Tests:** `backend/tests/integration/test_auth.py::test_session_answers_200_signed_in_or_not`; the frontend's app and auth tests use it through the fake backend.

### D-056 — Restore the 3D overview as the public landing page

**Proposed** · shared · 2026-12-08

**Supersedes** D-049's removal of `/overview`. Restores the D-030, D-037, D-038 and D-039 overview.

- **What:** the scroll-driven 3D overview, its scene code and assets (`public/scene/`), the wordmark footer, its strings and the `three`, `gsap` and `lenis` dependencies come back from the commit before D-049. A signed-out visitor at `/` sees the overview, with Create account and Sign in links; `/overview` stays reachable from the brand mark, the dock, the sign-in page and the not-found page.
- **Kept from D-049 and later:** after sign-in the user lands on the dashboard; the display-options landmark; coverage thresholds; static-host headers; the dashboard summary (D-053) and session check (D-055).
- **Why:** after the automated evaluation, the project is presented to a human jury. The overview tells the product's story (building → deconstruction → scanning → recovery) better than a sign-in form.
- **Cost:** the overview's code loads only on `/` (signed out) and `/overview` (dynamic imports); the dashboard and workspace bundles are unchanged. Its procedural scene builders are exempt from the complexity lint rule. The WebGL canvas still cannot be audited for contrast, so the automated accessibility audit covers the workspace and the sign-in pages, not the canvas.
