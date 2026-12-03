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


### D-025 — Job queue and worker: claim privileges, fencing, retries
**Proposed** · application · 2026-12-03
Implements D-010, DATABASE.md §4.5 and AUTH §5.4–5.5 (Task 06, migration `0004`). PostgreSQL is the queue; no broker. Choices the design left open:
- **Kinds now:** `media_pending_expiry` and `media_rendition`, both targeting `media_asset` through a composite tenant FK. Python's `JobKind` must equal the table's CHECK and the kinds the claim function accepts (tested). `inference_chunk` and `model_run_chunk_id` arrive in Task 08 with `model_run_chunk`. That migration adds the column and CHECKs and **drops and recreates** `core.claim_next_job` (as `core_job_claimer`, via `SET ROLE`) to add the column to its result. No jobs are enqueued yet: Task 07's upload flow is the first caller. No `priority` column: nothing needs it yet.
- **Claimer membership:** the bootstrap makes `core_migrator` the only member of `core_job_claimer`, `WITH INHERIT FALSE, SET TRUE, ADMIN FALSE`, and revokes any other membership. Migration `0004` refuses to run without it. The migrator never holds the claimer's privileges; it uses `SET ROLE` only to drop the function. `core_job_claimer` gets `CREATE` on `core` only for the moment of `ALTER FUNCTION … OWNER`.
- **Claimer RLS (narrower than AUTH §5.4's sketch):** column grants only, on `job` and `job_execution` only. Its SELECT policies show unfinished rows (`queued`/`running` jobs, `running` executions) plus the rows it finished in its own transaction (`finished_at = now()`). PostgreSQL requires that last part: an UPDATE whose WHERE reads the table must leave a row its SELECT policy shows. Its UPDATE policies allow only the moves the function makes (job → `running`/`failed`, execution → `lost`). FORCE RLS applies to it as to any non-owner, and a test shows that without its policy the function sees nothing.
- **Only the claim function starts an execution.** `core_app` has no INSERT on `job_execution`; it inserts jobs through column grants (so a new job is always `queued` with no attempts); and a trigger refuses a new non-null `current_execution_id` from any role but the claimer. Jobs and executions are never deleted. Final states never change, and an execution only moves once from `running`.
- **Fencing:** the execution id is the token. Heartbeat, finish, fail and cancel run in short tenant transactions as `core_app`. Finish and fail lock the job row and act only if it is `running` with that execution; otherwise they write nothing and return `not_current`, which also makes duplicate finalisation harmless. A handler's domain writes are an `apply` callback run inside the finishing transaction, so a stale worker never writes results. A finish is accepted while the token is still current, even after the lease time if nobody reclaimed it. The worker self-fences: with no successful heartbeat for a whole lease, it cancels its handler.
- **Retries:** a retryable failure re-queues the job with `available_at = now() + min(base · 2^(attempt−1), max)` (defaults: 30 s, max 1 h) while `attempts < max_attempts` (default 3). After that the job fails with `attempts_exhausted`, as does an expired lease on the last attempt. `PermanentJobError` fails at once. An unexpected exception is retryable `unexpected_error`, and only its class name is stored and logged, never its message. Error codes match `^[a-z][a-z0-9_]{0,63}$`; details are capped at 500 characters.
- **Outcomes:** *succeeded* (job and execution `succeeded`); *rescheduled* (execution `failed`, job back to `queued` with a later `available_at`); *failed* (job `failed`: permanent error or attempts exhausted); *lost* (an execution whose lease expired and was reclaimed); *cancelled* (job and any running execution `cancelled`, which fences the worker out).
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

  The preview uses the `rendition_*` columns (D-024) and is the image that inference will use. Its size limit is still to be agreed with Krish (`INFERENCE_RENDITION_MAX_PX`). A file that cannot be decoded is a handled outcome (`failed` with a code, no retries).
- **Jobs:** `jobs.fenced()` runs a step in a transaction that has locked a still-current execution, without finishing it. Expiry uses it to change status before its S3 deletes.
- **GPS** is read from EXIF and stored only if the organisation's `settings.store_gps` is true (default false). `captured_at` is taken from EXIF only when it has a time-zone offset.
- **Known limitations (accepted for the pilot):**
  - `complete` hashes the whole object inside the request, which takes several seconds for a 500 MB video. Moving verification into a job is a later option.
  - Rendition objects written by an execution that never finalised (a stale worker) are left in its execution prefix. Cleaning them up waits for asset deletion.
  - The upload window is computed by the database, while URL lifetimes are signed with the API host's clock. Clock skew shortens or lengthens URLs slightly; the database window always decides.
  - A checksum mismatch rejects the asset permanently. The client starts a new intent.
  - Asset deletion (`uploaded → deleted`), duplicate-hash warnings and automatic blurring are not implemented.

### D-027 — Model runs, mock inference, predictions and reviews
**Proposed** · application · 2026-12-03 · mock defaults **pending Krish**
Implements DATABASE §4.5, DATA_FLOW §5 and API_CONTRACTS §3.2–3.5 (Task 08, migration `0006`). D-004 (Accepted) is **not** amended and no shared contract or taxonomy is published: everything below the "pending Krish" list is a labelled mock default inside the backend (`app/modules/inference/`), written so it can be replaced.
- **Schema:** `model_run`, `model_run_chunk` (its id is the stable inference `request_id`; the fingerprint is immutable), `model_run_input` (a snapshot of exactly what was sent: rendition key, SHA-256, width, height, preprocessing version), `prediction` (append-only), `human_review` (append-only). Composite organisation foreign keys, FORCE RLS and no delete or truncate on any of them; `core_app` can update only the state columns of the run, chunk and input tables, and triggers refuse illegal moves and any change to a terminal row. An input must reference media of its run's inspection (composite FK `media_asset (organization_id, inspection_id, id)`).
- **D-024:** a run is created only for an `open` inspection, under `lock_open_inspection`, with a `BEFORE INSERT` guard in the database.
- **Jobs:** `inference_chunk` has a typed `job.model_run_chunk_id` (one job per chunk, no polymorphic target). The kind CHECK, the target CHECK, the guard function and `core.claim_next_job` were recreated exactly as in D-025 (`core_job_claimer` ownership, column grants, FORCE RLS, leases, fencing). `jobs.fail(..., on_failed=...)` and the `FailureAware` handler protocol let a chunk fail with its job. Lock order is always job → chunk → run.
- **Prediction types are `instance`, `region` and `composition`,** replacing `detection | segmentation` in DATABASE §4.5: an *instance* is a countable object (box, optional mask), a *region* is a material area (mask, area fraction), a *composition* is a set of class fractions. Coordinates are normalised 0–1 in the upright rendition that was sent. Masks are PNGs in object storage (key, size and SHA-256 in the payload, never base64).
- **Rendition provenance:** `media_asset.rendition_version` (`core-preview-1`, set by the rendition worker) is copied to each input as its preprocessing version. The preview size stays `MEDIA_PREVIEW_MAX_PX`; nothing fixes 2048.
- **API:** create and retry **require an `Idempotency-Key`** (same body replays, a different body is `409`). `POST /model-runs` (202), `GET /model-runs`, `/{id}`, `/{id}/inputs`, `/{id}/predictions`, `POST /{id}/cancel`, `POST /{id}/retry`, `GET /predictions/{id}`, `POST/GET /predictions/{id}/reviews`, `POST/GET /media/{id}/reviews` (added detections). Starting and cancelling a run needs `inspection.write`; reviewing needs `review.submit`; reading needs `org.read`.
- **Execution:** the worker re-signs the rendition URLs on every dispatch and recomputes the fingerprint, which excludes URLs, expiry and attempt id. No transaction is open during inference or S3 calls. Masks and `raw_result.json` are written under `.../chunks/{chunk}/executions/{execution}/`; only the fenced finalisation records them and inserts predictions (`ON CONFLICT DO NOTHING`), so duplicate delivery and stale executions change nothing. Transient whole-request failures retry at job level; a permanent per-item error finishes only that input. Terminal states never reopen. Run status: all inputs succeeded → `succeeded`; some → `partially_succeeded`; none and cancel requested → `cancelled`; else `failed`. Cancelling never deletes results.
- **Retry:** a user retry is a new run (`retry_of_model_run_id`) with only the failed or cancelled inputs that are still eligible.
- **Reviews:** accepted, corrected (label and/or geometry, validated against the prediction's type and the taxonomy), rejected, and added (a missed detection on an image, no prediction id). Append-only; the current review is the latest. A review never changes a prediction and never creates an inventory record (Task 09).
- **Reconciliation:** a job the claim function fails by itself (lease expired on the last attempt) cannot call `on_failed`. Cancel, retry and the explicit `POST /model-runs/{id}/reconcile` repair such a run; **reads never write** (Task 09 follow-up).
- **`ObjectStorage.presign_get_for_service`** signs with `S3_ENDPOINT_URL`, because the in-process mock runs on the host. The internal endpoint stays for the future HTTP adapter.
- **Mock (`source = 'mock'`, `adapter = 'mock'`):** `MockInferenceClient` returns hand-written fixtures chosen by media id and never looks at a photo. It implements the proposed service behaviour: new id accepted, same id and fingerprint returns the stored state without new inference, a different fingerprint is `409 request_fingerprint_mismatch`, GET by id, `410` after retention (`MOCK_INFERENCE_RETENTION_S`, 7 days), SHA-256 checked on every download. Settings: `INFERENCE_CHUNK_SIZE` (8), `INFERENCE_MAX_MEDIA_PER_RUN` (200), `INFERENCE_MIN_CONFIDENCE` (0.25), `INFERENCE_MEDIA_URL_TTL_S`, `INFERENCE_POLL_*`, `MOCK_INFERENCE_ASYNC`.
- **Pending Krish (all are mock defaults today):** contexts (`pre_demolition_components`, `incoming_load_materials`) and their task sets; taxonomies (`mock-components`, `mock-materials`, version `mock-0`); instance-versus-region semantics; box format and mask format in transit (polygons here, PNG after normalisation); coordinate frame; input size and preprocessing version; per-media status and error codes; model and taxonomy provenance fields; replay, request-id and retention behaviour; sync versus async answers; chunk size.
- **Known limitations:**
  - The mock keeps its records in one process, so two workers do not share them. At worst a repeated, free, deterministic mock inference; predictions are still written once.
  - There is no HTTP adapter yet.
  - Execution prefixes of stale executions are left behind (cleanup waits for asset deletion).
  - There is no endpoint for the current result per media across runs, and no `/loads/{id}/composition`.
  - There is no push or SSE; clients poll.
  - A run whose job the claim function failed looks `running` until cancel, retry or `POST /model-runs/{id}/reconcile` repairs it; no worker sweeps for these yet.

### D-028 — Component inventory and evidence
**Proposed** · application · 2026-12-03 · category vocabulary is the **mock** taxonomy, pending Krish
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
- **Not built:** the workflow screens, upload, viewer, overlays, review, inventory screens (Task 11 and later). D-028 and the Krish-dependent decisions are unchanged.
- **Limitations:** the member list, organisation settings and password flows are not built; there is no end-to-end (Playwright) test yet; the production build is not deployed anywhere.

