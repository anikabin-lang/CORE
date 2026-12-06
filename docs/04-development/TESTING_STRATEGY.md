# Testing Strategy

**Owner:** Application workstream (ML tests are owned by the AI workstream in `ml/tests/`) · **Status:** Phase 1.0, revised 2026-12-03

## 1. Layers

| Layer | Where | Tools | What |
|---|---|---|---|
| Backend unit | `backend/tests/unit/` | pytest | Services with fakes, permission mapping, schema validation, fake inference client determinism |
| Infrastructure | `infrastructure/scripts/check-local-env.sh` | POSIX sh + boto3 | PostgreSQL 18, S3 compatibility (presign, CORS, multipart, internal/public endpoints), image architectures |
| Backend integration | `backend/tests/integration/` | pytest + real Postgres 18 + S3 (Compose or CI service) | Repositories, migrations, API endpoints through FastAPI's `TestClient` (Starlette 1.10 uses `httpx2` as its transport; `httpx` with TestClient is deprecated), worker job lifecycle |
| Frontend unit/component | `frontend/src/**/*.test.tsx` | Vitest + Testing Library + MSW | Forms, tables, overlay coordinate maths, review interactions |
| Contract | `tests/contract/` | pytest + jsonschema | `contracts/inference/v1/examples/*` validate against the schemas; backend normalisation accepts every example; OpenAPI snapshot diff |
| End-to-end | `tests/e2e/` | Playwright | Key journeys against the Compose stack with the real model service |

The database is never mocked in integration tests. Postgres-specific behaviour (SKIP LOCKED, jsonb, constraints) has to be tested for real.

**Test database (Task 03).** Integration tests run against a dedicated database, never the development one. `CORE_TEST_DATABASE_URL` (`core_app`), `CORE_TEST_MIGRATION_DATABASE_URL` (`core_migrator`) and `CORE_TEST_ADMIN_DATABASE_URL` (superuser, used only to recreate and bootstrap the test database) name it; locally they are derived from `infrastructure/.env` as `<POSTGRES_DB>_test`. A guard (`backend/tests/testdb.py`) fails the run unless the name ends in `_test`, differs from the development database and all three URLs agree. Each session drops and recreates that database (via the maintenance database `postgres`), runs the bootstrap **without rotating role passwords** (roles are shared with the development database) and `alembic upgrade head`. Password behaviour is tested on a throwaway probe role. Migration-cycle tests use a second scratch database, `<name>_migrations_test`.

**Security tests run as `core_app`.** Fixtures assert `current_user` and `session_user` are `core_app` and that it is neither superuser nor BYPASSRLS. Seed data is written by `core_app` inside the right tenant context. Superuser connections are used only for setup and for tests of the bootstrap and of `/readyz` refusing unsafe roles.

## 2. Must-have tests (MVP)

- **Tenant isolation:** for each org-scoped resource, a user from org B gets `404` for org A's records, in both list and get.
- **RLS and roles** (`AUTH_AND_ACCESS_CONTROL.md` §5.6): fail-closed with no tenant set; cross-tenant reads and writes blocked as `core_app`; composite FKs reject cross-org parents; the claim function sees all orgs while `core_app` does not; `EXECUTE` revoked from `PUBLIC`; hardened `search_path`.
- **Permissions:** each role × each protected action matches the matrix in `AUTH_AND_ACCESS_CONTROL.md`.
- **Authentication** (Task 04, as `core_app`): login failures indistinguishable (body and Argon2 work); hashes only, for passwords, sessions and invitation tokens; cookie flags; CSRF (double submit and session binding); session rotation, logout, idle and absolute expiry, disabled users; throttling per account and IP, including concurrent bursts; invitation single use, expiry, revocation, concurrent acceptance and no cross-organisation visibility; `/me` shows only active memberships; audit and `auth_event` rows carry no secrets.
- **Core domain** (Task 05, as `core_app`): every composite tenant key rejects a cross-organisation parent; inspection subject and context rules; origin rules; append-only weighbridge records and same-load corrections; media ownership and the open-inspection trigger; `404` for another organisation's ids on every id route; `422` for foreign ids in bodies; role × endpoint matrix; service-level permission checks; every state transition pair; audit events.
- **Job queue and worker** (Task 06, real PostgreSQL, `test_jobs_db.py`, `test_worker.py`): tenant work as `core_app`, and cross-organisation claiming only through `core.claim_next_job`. Covered: Python kinds equal the database's; argument validation; claims across organisations; `core_app` sees and changes only its own organisation's jobs and cannot insert executions, start one or bypass the queue; the claimer's exact privileges (column grants on the two queue tables, nothing else, owns only the function, hardened `search_path`, `EXECUTE` for `core_app` only); the claimer's view (via `SET ROLE` from `core_migrator`) is unfinished rows only; FORCE RLS binds the SECURITY DEFINER (without its policy it sees nothing); 10 concurrent claimers get one job once; 30 jobs over 10 claimers are each claimed once; a locked row is skipped; lease takeover (old execution `lost`, stale heartbeat, finish and fail write nothing, B's result stands); heartbeat extends the lease; duplicate finalisation; backoff, attempts exhausted, permanent failure, cancellation; state-machine triggers; enqueue rollback; worker lease loss, heartbeats, no open transaction during a handler, graceful shutdown, secret-free error storage and logs; a failing `apply` (SQL error) is rolled back and rescheduled, and an exception escaping an iteration does not stop the worker. Mutation check (2026-12-03): removing the finish token check fails `test_stale_worker_cannot_finish_after_takeover`; removing `SKIP LOCKED` fails `test_claim_skips_a_job_being_finalised`.
- **Media uploads, expiry and renditions** (Task 07, real PostgreSQL as `core_app` and real SeaweedFS; `test_media_api.py`, `test_media_jobs.py`; unit: `test_media.py`, `test_renditions.py`). Files are uploaded through the signed URLs, as a browser would, and every sample is generated in memory; no media is committed. Multipart runs with a 6 MiB threshold and 5 MiB parts. Covered:
  - **Uploads:** single and multipart uploads; signed type, length and `If-None-Match` (wrong type or length `403`, overwrite `412`); missing parts are `upload_incomplete`; size, type, content and checksum mismatches are `rejected`; completion is idempotent and write-once; abort; idempotency (same key gives the same assets with fresh URLs, a different body gives `409`, and nothing is duplicated); `503` without storage.
  - **Security:** membership, permissions, cross-organisation `404`, no keys, bucket or GPS in responses.
  - **Expiry:** abandoned uploads are removed; a completed upload is never touched; expiry then completion; completion and expiry racing in both orders (a pause after verification, and a held row lock); retry and repeat are harmless; cancelled and rejected assets are cleaned.
  - **Renditions:** upright, sRGB, metadata-free preview and thumbnail; GPS only with `store_gps`; HEIC; PNG with alpha; documents `not_applicable`; unreadable images fail without retry; storage errors retry and exhausted attempts read as `failed`; a stale worker's output is never recorded.

  The test bucket is `<S3_BUCKET>-test` (or `CORE_TEST_S3_BUCKET`). A guard (`tests/teststorage.py`) refuses any name without the `-test` suffix or equal to `S3_BUCKET`, and empties the bucket at the start of each session. Mutation check (2026-12-03): completion ignoring the locked status fails the race test, and expiry deleting regardless of status fails two expiry tests.
- **Model runs, inference (test fake) and reviews** (Task 08; `test_inference_runs.py`, `test_inference_db.py`, `test_inference_api.py`, unit `test_inference.py`; real PostgreSQL as `core_app` and real SeaweedFS, mock inference only): freezing of membership, rendition hash and size; idempotent create; nothing left after a failed create; closed inspections; end-to-end results with masks; crash after submit without repeated inference; refreshed URLs with an unchanged fingerprint; fingerprint mismatch; integrity mismatch of one input; transient retry, exhaustion, reconciliation of a lapsed last lease; stale-execution fencing; duplicate delivery; partial success; user retry; cancellation (queued, after a chunk, finished, racing the worker); append-only predictions and reviews; cross-organisation isolation and permissions; accepted, corrected, rejected and added reviews. Every integration test also cancels the jobs it leaves behind (`conftest._cancel_leftover_jobs`), so a backoff or lease cannot expire inside a later test.
- **Prediction immutability:** no code path updates a `prediction`, and reviews append.
- **Job and model-run lifecycle** (`DATA_FLOW.md` §4–6):
  - job claim, heartbeat, lease expiry and reclaim (old execution `lost`), attempts exhausted;
  - a stale lease token can neither heartbeat nor finalise;
  - rollup precedence: all succeeded, partial, cancelled with none succeeded, failed;
  - cancel while queued and while submitted;
  - user retry creates a new run;
  - a crash after submission does not duplicate predictions;
  - same request ID with a different fingerprint gives `409`;
  - a repeated request with refreshed URLs is replayed, not re-run;
  - typed job targets: the `CHECK` constraint rejects a mismatched kind and target.
- **Component inventory** (Task 09; `test_inventory_db.py`, `test_inventory_api.py`, plus RLS table sets in `test_rls.py`): only accepted or corrected current reviews (and `added` reviews) support an item; raw, rejected, superseded and unreviewed predictions, regions and other surveys' media are refused by the service and by PostgreSQL; one detection, one active item (also under concurrency); several photographs per item; cross-organisation references rejected; edit, confirm and withdraw rules and permissions (viewer and operator read only); audit events; predictions and reviews byte-identical afterwards; drafts block survey completion, withdrawn ones do not, the completed survey is frozen; a deterministic and a repeated race between completion and item creation. Reads of a model run never write (`test_inference_runs.py`).
- **Provenance:** runs and predictions persist `source="live"`; only the model service produces them.
- **Upload flow:** intent → PUT → complete, rejecting wrong type or size or a missing object.
- **Migrations:** `alembic upgrade head` on an empty database, and `downgrade -1` and back up for the latest migration.

## 3. E2E journeys (Phase 1.1 for 1–2)

1. **Post-demolition:** log in → create a load with origin and weighbridge values → start an inspection → upload two images → run AI → see boxes and masks → accept one prediction, correct one, reject one.
2. **Pre-demolition:** create project → building → survey → inspection by floor → upload → run AI → review → create an inventory item from reviewed detections → confirm → export CSV.
3. Load composition, predicted vs reviewed (Phase 2).
4. Issue a material passport (Phase 3) → print view.

## 4. Test data

- Factories (`factory_boy` or simple builder functions) for backend entities.
- Fixture images: a few small, licence-safe images in `tests/fixtures/media/`, under 200 KB each. **No customer media in git.**
- Inference fixtures come only from `contracts/inference/v1/examples/`, shared with the AI workstream.

## 5. CI gates

Every push to `main` that touches `backend/` runs `.github/workflows/backend.yml`: `uv sync --locked`, ruff (lint and format), mypy, unit tests, then five integration steps (migrations upgrade/downgrade/upgrade and bootstrap; tenant isolation, RLS and database rules; job queue and worker; media uploads, expiry and renditions; API, authentication and permissions). They run against a throwaway PostgreSQL 18.7 container and a throwaway SeaweedFS 4.56 container, whose passwords and S3 keys are generated (and masked) per run, so no credential is committed. In CI, integration tests **fail** rather than skip if the database or object storage is unavailable (`CORE_REQUIRE_DB_TESTS=1`), and an unsafe test-database configuration always fails. Contract and frontend workflows follow in later tasks. E2E runs on push once it exists (Phase 2). A red `main` is fixed before new feature work.

## 6. Coverage

No numeric target. Aim for complete coverage of tenancy, permissions, the job lifecycle and contract normalisation, which are the places where silent bugs are expensive.
