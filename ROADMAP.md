# Roadmap

Phases are capability milestones, not dates.

## Phase 0A — Shared foundation ✅
Root docs, product context, workstream ownership, decision log, repository layout.

## Phase 0B — Application foundation ✅ (pending review)
Application architecture, database design, API and inference contract design, auth model, media storage, deployment outline, development guidelines and the directory skeleton. **No application implementation.**

## Phase 0B (AI) — AI foundation (Anika, in parallel)
Material taxonomy v0, dataset strategy, model candidates, inference-service shape, first version of `contracts/inference/v1` schemas.

## Phase 1 — Walking skeleton
- Docker Compose stack: Postgres, MinIO, API, worker, frontend.
- Backend: auth (session), organisations, memberships, sites, projects; Alembic baseline migration.
- Media: presigned upload, completion, thumbnails.
- Inference: `ModelRun` job lifecycle against a **mock inference adapter** (labelled mock data).
- Frontend: navigation, login, project CRUD, load list/detail, media upload, inspection screen with mock detections and masks.
- CI: lint, type-check, unit and integration tests.

## Phase 2 — Inspection and review MVP
- Real inference service connected through the v1 contract.
- Human review: accept, correct or reject; correction editing for labels and boxes; review queue.
- Incoming loads with manual weighbridge records.
- Material composition tables per load and per project.
- Audit events for every state change.
- Correction export for the AI workstream (dataset feedback loop).

## Phase 3 — Traceability MVP
- Pre-demolition surveys (basic).
- Material passport v0 (generated from load, review and project data; printable).
- Basic reporting: tonnage by material, review rates, model performance against human review.
- First staging deployment.

## Phase 4+ — Extensions
Component assets and reuse inventory, demolition events, processing batches, recovered output lots, laboratory tests, dispatch, buyer acceptance, external buyer access, weighbridge integrations, final visual identity, richer visualisation.
