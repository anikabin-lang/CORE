# Status

**Last updated:** 2026-12-03 · **Current phase:** Phase 1.1 (application walking skeleton), Tasks 01–07 done. Phase 1.0 is recorded, with shared items pending Anika.

## Done (published to `origin/main`)

- **Phase 0A (shared foundation)** and **Phase 0B (application foundation):** see [`docs/phase-reports/PHASE_0B_APPLICATION_COMPLETION.md`](docs/phase-reports/PHASE_0B_APPLICATION_COMPLETION.md).
- **Phase 1.0 (architecture alignment), application side:**
  - decisions D-006 to D-011 revised; D-014 to D-022 added;
  - architecture docs reconciled: inspection-centred model; job, execution, chunk and input model; RLS and roles; component inventory; India as the first jurisdiction; PostgreSQL 18; SeaweedFS.
- **Phase 1.1 Task 01 (local infrastructure):**
  - `infrastructure/docker-compose.yml` (PostgreSQL 18.7, SeaweedFS 4.56, bucket/CORS init);
  - `.env.example`;
  - `infrastructure/scripts/check-local-env.sh`. All essential checks pass natively on macOS/ARM64.

- **Phase 1.1 Task 02 (backend skeleton):** FastAPI app factory, settings, async SQLAlchemy engine, `tenant_session` (transaction-local tenant context, verified against PostgreSQL 18), JSON logging with request IDs, RFC 9457 errors, `/healthz` and `/readyz`, ruff/mypy/pytest, and the `backend` GitHub Actions workflow.
- **Phase 1.1 Task 03 (identity database, roles, RLS):** bootstrap for the `core_migrator`, `core_app` and `core_job_claimer` roles (`python -m app.admin.bootstrap`); Alembic in `database/`; migration `0001` with organization, user, session, membership, invitation, audit_event and idempotency_key; forced RLS on tenant tables; composite tenant keys; minimal `core_app` grants; append-only audit. Tested as `core_app` on a dedicated test database; `/readyz` refuses roles that bypass RLS.
- **Phase 1.1 Task 04 (authentication, sessions, permissions):** the bootstrap no longer rotates the shared role passwords (explicit `--rotate-passwords`); Argon2id login with uniform failures and PostgreSQL-backed throttling; server-side sessions (hashed tokens, idle and absolute expiry, rotation); CSRF; `/api/v1/auth/*`; permission matrix; members and invitations with token-scoped RLS acceptance; `create_organization` CLI; migration `0002` (`auth_event`, `auth_throttle`). D-023.
- **Phase 1.1 Task 05 (core business domain):** migration `0003` with site, project, building, pre_demolition_survey, incoming_load (declared origin), weighbridge_record (append-only, net-only or gross/tare, same-load corrections), inspection (one subject, `open | completed | void`) and media_asset (one owner, metadata only); APIs for both workflows with permissions, audit, lifecycle rules and cursor pagination. D-024.
- **Phase 1.1 Task 06 (job queue and worker):** migration `0004` with `job` and `job_execution` (typed `media_asset` target, controlled kinds, trigger-enforced states, append-only), `core.claim_next_job` owned by `core_job_claimer` with column grants and RLS policies limited to unfinished queue rows; bootstrap grants `core_migrator` `SET`-only membership of the claimer; transactional enqueue; worker (`python -m app.worker`) with leases, heartbeats, fencing by execution id, backoff retries, cancellation and graceful shutdown. D-025 (including known limitations: one job per worker process, no per-organisation fairness, no retention yet).
- **Phase 1.1 Task 07 (media upload, storage and processing):** migration `0005`, which adds media statuses `expired` and `cancelled`, the upload window, multipart, verification and processing state, and a transition trigger. Idempotent upload intents (`Idempotency-Key` required) create a pending asset and its `media_pending_expiry` job in one transaction. Uploads go straight to storage: a signed single PUT, or multipart above 16 MB, write-once (`If-None-Match: *`). `complete` checks parts, size, type (magic bytes) and a streamed SHA-256 with no transaction open, then locks the row and accepts only a still-pending asset. Expiry and rendition handlers: HEIC, EXIF orientation, sRGB, metadata and GPS stripped, preview and thumbnail under execution-scoped keys, recorded only by the fenced apply. Documents and videos are `not_applicable` (no video processing). CI now runs SeaweedFS 4.56 and the media tests. D-026, which includes a **licence flag**: the `pillow-heif` wheels are GPLv2 (x265) and HEVC may carry patent obligations, so a legal review is needed before commercial distribution.
- **Phase 1.1 Task 08 (mock inference, predictions, human review):** migration `0006` with `model_run`, `model_run_chunk` (id = inference request id), `model_run_input` (frozen rendition snapshot), append-only `prediction` and `human_review`, and the `inference_chunk` job kind (typed `model_run_chunk_id`; `core.claim_next_job` recreated). Runs need an open inspection and an `Idempotency-Key`; the worker re-signs URLs, checks the fingerprint, calls a **mock** adapter (fixtures, `source = mock`; request id, fingerprint, replay, 409, expiry) and finalises results only through the fenced apply. Partial success, retry as a new run, cancellation, and prediction-level reviews (accept, correct, reject, add). D-027 lists what still needs Anika. No real AI, no inventory.
- **Phase 1.1 Task 10 (frontend skeleton):** `frontend/` with React 19, TypeScript 6, Vite 8, React Router 8, TanStack Query 5 and a client generated from a committed OpenAPI snapshot. Sign-in and sign-out (session cookie, in-memory CSRF token, nothing in web storage), session-expiry handling, protected routes, organisation switcher validated against `/me` and the server, a responsive shell (header, account menu, drawer navigation for tablets), toasts, loading, error and empty states, a table, and the **MOCK DATA** marker for `source = mock`. 31 frontend tests; a new CI workflow. D-029.
- **Phase 1.1 Task 09 (component inventory and evidence):** migration `0007` with `component_inventory_item` and `component_evidence`. Inventory is created only by an explicit human action, from a prediction whose **current** review is accepted or corrected (an `instance`), from an `added` review, or manually; several photographs support one item; the database enforces eligibility, survey and tenant consistency, one active item per detection, and the draft, confirmed and withdrawn moves. A survey cannot complete with a draft item and a completed survey's inventory is frozen, race-safe through survey row locks. Reads of model runs no longer write (`POST /model-runs/{id}/reconcile`). D-028 records the unresolved question whether all inspections must close before a survey completes (not enforced). Category vocabulary is still the **mock** taxonomy.

- **Phase 1.1 Task 11 (operational workflows and media upload UI):** responsive, organisation-scoped screens for sites, projects, buildings, surveys, incoming loads (declared origin and measured weighbridge records shown apart, corrections as new records), and inspections under a survey or a load (complete, void, media). Controls follow the backend's role matrix and state machines (a hint only; `403`/`409` are shown). Direct-to-storage uploads: single and multipart presigned, per-file progress, completion with SHA-256, abort, retry, and URL refresh by replaying the same `Idempotency-Key` and body. 74 frontend tests. No backend change.

## Phase A2.1 — Public self-registration (2026-12-06, `feat/a2.1-public-registration`)

- **D-047 (Accepted 2026-12-06 by Anika and Anika):** `PUBLIC_REGISTRATION_ENABLED` (default `false`), migration `0009` (`auth_event` + `auth_throttle`), `POST /api/v1/auth/register` with atomic `core_app` provisioning, `TRUSTED_PROXY_CIDRS` (default empty), and frontend `/`, `/register`, `/login`, `/logout`, `/dashboard` routes.

## Local AI integration (2026-12-05, committed locally, not pushed)

- Incoming-load photographs can be segmented by a real local model: package `core-seg-e2-seed123-repro` `v1.0`, service `ml/serving/`, contract `1.0-draft.2`, backend `http` adapter, migration `0008`, results screen (D-046, **Proposed**). The mock remains the default.
- Verified locally end to end in a browser. See [`docs/03-ai-and-data/INFERENCE_SERVICE.md`](docs/03-ai-and-data/INFERENCE_SERVICE.md).
- **Research baseline only:** not production or field validated, not tested on the sealed test set; rigid plastic and textile are weak. Pre-demolition component detection has no real model.
- For Anika to review: the changes under `backend/`, `database/`, `frontend/` and D-046.

## Pending Anika

- **Windows/AMD64 native run** of `check-local-env.sh` ([`docs/04-development/LOCAL_SETUP.md`](docs/04-development/LOCAL_SETUP.md) §7).
- **D-021:** how to mark the inference contract as a draft (keep `v1/` with `1.0-draft.N`, recommended, or `v0/` with an amended D-004).
- **D-027 mock defaults:** contexts, taxonomies, instance versus region, box and mask format, coordinates, input size and preprocessing version, per-media status, provenance, replay and retention are labelled mock defaults (see D-027).
- **D-020 (service side):** request ID and fingerprint behaviour, `GET` replay, `409` on mismatch, retention, refreshed signed URLs.
- **D-017:** confirm moving pre-demolition and component inventory into Phase 1.
- Contract topics in `docs/02-architecture/API_CONTRACTS.md` §4 (contexts, taxonomies, instances vs regions, box/mask format, coordinate frame, rendition size, per-media status, provenance, sync vs async). These are needed before Phase 2, not for Phase 1.1, because the mock adapter uses the application's proposed defaults.

## In progress

- **Frontend redesign and the rest of Task 11 (not yet committed):** the CORE Overview (`/overview`, D-030, opening on the story's first frame over the city, in clear air, D-039; a planted city and a working site, D-037; ground surfaces without overlaps or flicker, D-038); a figures dashboard built only from list endpoints, D-040; the workspace in Corbel's style (pastel glass, ink tabs, a tools dock, four palettes in light and dark), D-041; one design system and a new shell for the whole app; inspection gallery, viewer and prediction review; model runs; component inventory; members and invitations; public invitation acceptance; an operational dashboard (D-031). Two Playwright journeys in `frontend/e2e/`, run only against a disposable `*_test` backend.
- Phase 0B (AI workstream): taxonomies, dataset strategy and inference-service design (Anika).

## Open items

- Product and pilot questions in `CONTEXT.md`: pilot customer type; obligations under the C&D Rules 2025 and the DPDP Act; GPS and photo privacy; training consent; data residency; resumable uploads; field validation of `core-seg-e2-seed123-repro v1.0`.

## Current MVP Scope (`D-048`, 2026-12-06)

- **After-demolition exclusive MVP:** Active UI, guided setup, API creation routes, worker inference handlers, and mock fixtures exclusively serve **After-demolition (`incoming_load`)** workflows (`core-seg-e2-seed123-repro v1.0` + FFmpeg video frame extraction + EN/HI UI). Before-demolition (`pre_demolition`) surveys, creation routes (`422`), and `pre_demolition_components` mock inference are disabled and deferred to Phase 4+, while existing historical tables/records and applied Alembic migrations (`0001`–`0012`) remain preserved.

## Next

- Review and commit the redesign (D-030, D-031); run the Playwright journeys in CI against a disposable backend.
- Product/legal: HEIC/HEVC licence review (D-026); agree the inference rendition size with Anika (`INFERENCE_RENDITION_MAX_PX`; previews are 2048 px now).
- Decisions needed before the pilot: password reset, platform-admin powers, retention of auth data (AUTH §4).

## Application code

Local infrastructure (Task 01), the backend skeleton (Task 02) the identity schema with roles and RLS (Task 03), authentication with sessions, CSRF, permissions and invitations (Task 04), and the core domain: sites, projects, buildings, surveys, loads, weighing, inspections and media metadata (Task 05), the PostgreSQL job queue with its worker loop (Task 06), media uploads with verification, expiry and image renditions (Task 07), model runs with a mock inference adapter, predictions and human reviews (Task 08), and the component inventory with its evidence rules (Task 09), the frontend skeleton (Task 10), and the first workflow screens with media upload (Task 11). The image viewer, review, inventory and members screens are built but not yet committed (D-031). No real inference yet.
