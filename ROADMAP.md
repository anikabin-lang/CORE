# Roadmap

Phases are capability milestones, not dates. Phase 1 has numbered sub-phases (D-022). Tasks inside a sub-phase are numbered `Task 01`, `Task 02`, ….

> **MVP Scope Focus (`D-048`, 2026-12-06):** CORE's active MVP focuses exclusively on **After-demolition (`incoming_load`) material recovery**. Before-demolition (`pre_demolition`) surveys, reusable-component detection, and active creation flows are deferred to **Phase 4+ / Future Capabilities** (`D-048`); historical database tables and records remain intact.

## Phase 0A — Shared foundation ✅
Root docs, product context, workstream ownership, decision log, repository layout.

## Phase 0B — Application foundation ✅
Application architecture, database design, API and inference contract design, auth model, media storage, deployment outline, development guidelines and the directory skeleton. **No application implementation.**

## Phase 0B (AI) — AI foundation (Anika, in progress)
Component and material taxonomies v0, dataset strategy, model candidates, inference-service shape, first draft of `contracts/inference/v1` schemas.

## Phase 1 — Walking skeleton (both workflows, mock inference)

### Phase 1.0 — Architecture alignment
Final application architecture: inspection-centred data model; job, execution, chunk and input model; idempotency and recovery; RLS and roles; component inventory; India as the first jurisdiction; technology baselines. Recorded in `DECISIONS.md` (D-006 to D-022) and `docs/02-architecture/`. **Open:** agreement with Anika on the shared inference items (D-020 service behaviour, D-021 draft marking) and confirmation of D-017.

### Phase 1.1 — Application walking skeleton

| Task | Scope | Exit check |
|---|---|---|
| 01 ✅ | Compose: PostgreSQL 18, SeaweedFS, bucket/CORS init, `.env.example`, S3 compatibility checks | Checks pass natively on macOS/ARM64 ✅ and on Windows/AMD64 (pending Anika) |
| 02 ✅ | Backend skeleton: uv project, app factory, config, logging, `/healthz`, `tenant_session`, problem+json errors; CI (ruff, mypy, pytest) | CI green on `main` |
| 03 ✅ | Migration `0001`: roles, identity tables, audit_event, idempotency_key, RLS helpers | RLS fail-closed and cross-tenant tests; upgrade/downgrade/upgrade |
| 04 ✅ | Auth: sessions, CSRF, Argon2, permissions, `/me` | Role × action matrix tests |
| 05 ✅ | Migration `0003` (Task 04 added `0002`): site, project, building, survey, incoming_load (with origin), weighbridge_record, inspection, media_asset + CRUD | Cross-org FK rejected; 404 tests per endpoint |
| 06 ✅ | Migration `0004`: job, job_execution, `core.claim_next_job` (plus `core_job_claimer` grants and the `core_migrator` membership deferred from Task 03); worker loop with lease and heartbeat | Cross-org claim, lease reclaim, stale finalise rejected |
| 07 ✅ | Migration `0005` (D-026). Media: upload intent → PUT → complete; enqueue `media_pending_expiry` and `media_rendition` (transactional enqueue) and register their handlers → rendition and thumbnail | Upload tests incl. wrong type, size and missing object |
| 08 ✅ | Migration `0006` (D-027): model_run, input, chunk, prediction, human_review; `inference_chunk` job kind with `model_run_chunk_id` (recreate `core.claim_next_job`, D-025); **mock** adapter with request ID, fingerprint and replay (real adapter waits for Anika); normaliser; fenced finalise; rollup; prediction-level reviews | Lifecycle tests in `TESTING_STRATEGY.md` §2 |
| 09 ✅ | Migration `0007` (D-028): component_inventory_item, component_evidence, inventory API, survey-completion rule; reads of model runs made read-only | Evidence and survey-completion rules |
| 10 ✅ | Frontend skeleton (D-029): Vite, React 19, router, Query, generated client, login, org switcher, **MOCK DATA** badge | Typecheck, lint and Vitest green |
| 11 | Frontend flows: load → inspection → review; building → survey → inspection → review → inventory | Both Playwright journeys pass. **Partly done (Task 11):** sites, projects, buildings, surveys, loads, weighbridge, inspections and media upload, tested with Vitest. Still to do: image viewer, prediction review, inventory screens and the Playwright journeys |
| 12 | Draft contract schemas and examples, with Anika (shared) + contract tests | Examples validate; the normaliser accepts every example |

Tasks 10–11 may be split into a Phase 1.2 if 1.1 grows too large.

### Phase A2 — Public registration and organisation onboarding (`D-047`, Accepted)
- **A2.1 (implemented on `feat/a2.1-public-registration`):** `PUBLIC_REGISTRATION_ENABLED`-gated `POST /api/v1/auth/register` (default `false`), migration `0009`, atomic `core_app` provisioning of user + organisation + active `org_admin` membership + session, `TRUSTED_PROXY_CIDRS` (default empty), and frontend `/`, `/register`, `/login`, `/logout`, `/dashboard` routes.
- **A2.2–A2.4 (planned):** organisation profile/settings updates (`PATCH /orgs/{org_id}`), extended cross-org & security hardening, and expanded invitation/member management flows.

## Phase 2 — Real inference and review MVP
> **Partly built locally (2026-12-05, D-046 Proposed):** a research-baseline segmentation model for incoming loads behind contract `1.0-draft.2`. Not frozen at `1.0`, not field-validated, no component model.
- Real inference service connected through the agreed contract (freeze `1.0`).
- Review queue, correction editing for labels and boxes.
- Load composition tables, predicted vs reviewed.
- Resumable or multipart uploads, if the pilot's networks need them earlier.
- Correction export for the AI workstream (dataset feedback loop, with organisation consent).

## Phase 3 — Traceability MVP
- Material passport v0 (from load, review and inventory data; printable).
- Basic reporting: tonnage by material, review rates, model performance against human review.
- First staging deployment (hosting region chosen with data residency in mind).

## Phase 4+ — Extensions & Deferred Capabilities
Before-demolition building surveys and reusable component AI/inventory (`D-048`, deferred from initial MVP), controlled linking between organisations (`cross_org_link`), demolition events, processing batches, recovered output lots (recyclable materials, reusable components, other recovered outputs), laboratory tests, dispatch, buyer acceptance, external buyer access, weighbridge integrations, final visual identity, richer visualisation.
