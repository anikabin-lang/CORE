# Phase 0B — Application Foundation: Completion Summary

**Workstream:** Application · **Date:** 2026-12-02 · **Status:** Complete

## Important context

When this phase started, the repository was **empty**. The Phase 0A shared foundation did not exist yet. With the team's agreement, Phase 0A root documents were written first, derived **only** from the Phase 0B brief, and then Phase 0B was completed on top of them. Product assumptions are marked **[assumption]** in `CONTEXT.md`, and technology choices are **Proposed** in `DECISIONS.md` (D-006 to D-013). The Phase 0A documents are a starting point that either workstream can refine directly.

## What was established

### Phase 0A (shared)
`README.md`, `CONTEXT.md`, `AGENTS.md`, `CLAUDE.md`, `DECISIONS.md`, `ROADMAP.md`, `STATUS.md`, `TEAM_WORKSTREAMS.md`, `.gitignore` and `.gitattributes` (LF line endings for the Mac + Windows team).

### Application architecture: `docs/02-architecture/`
| Document | Key content |
|---|---|
| `SYSTEM_ARCHITECTURE.md` | Modular monolith (API + worker), PostgreSQL, S3-compatible storage, inference service behind an adapter; module layout |
| `DATA_FLOW.md` | Material chain, load-inspection sequence, model-run state machine, correction feedback loop to AI, passport snapshotting, provenance rules |
| `DATABASE.md` | Conventions; all 21 entities with fields and relationships; **MVP core / MVP lite / future** tiers; ER diagram |
| `API_CONTRACTS.md` | `/api/v1` conventions and resource map; detailed upload → job → status → results → review endpoints; draft **model-agnostic inference contract v1** |
| `AUTH_AND_ACCESS_CONTROL.md` | Organisation/membership model, 5 roles, permission matrix, session-cookie auth, tenant enforcement |
| `FILE_STORAGE_AND_MEDIA.md` | Bucket key layout, presigned upload flow, accepted types and limits, thumbnails and masks, privacy and retention |
| `DEPLOYMENT.md` | Environments, deployable units, configuration variables, CI plan, hosting options (decision deferred) |

### Development documentation: `docs/04-development/`
`LOCAL_SETUP.md` (macOS / Apple Silicon requirements: Homebrew, OrbStack or Docker Desktop, uv + Python 3.12, Node 22 + pnpm), `FRONTEND_GUIDELINES.md`, `BACKEND_GUIDELINES.md`, `TESTING_STRATEGY.md`, `TROUBLESHOOTING.md`.

### Folder structure
`frontend/`, `backend/`, `database/{migrations,seeds}/`, `infrastructure/` and `tests/{contract,e2e,fixtures}/`, each with a README. These are placeholders only.

**One addition to the brief's structure:** a shared `contracts/inference/v1/` directory. The brief requires that the frontend not be coupled to a model architecture. A versioned schema owned by both workstreams is the simplest way to keep that boundary explicit and testable from both sides. Placeholder READMEs were also added for the AI-owned directories (`ml/`, `datasets/`, `scripts/ai/`, `docs/03-ai-and-data/`) so the repository layout is complete. Their contents remain Anika's.

### AI integration expectations
These are covered in `API_CONTRACTS.md` §3–4 and `DATA_FLOW.md` §2–4. They cover uploading inspection media, creating inference jobs (`ModelRun`), status polling, detection, segmentation-mask and composition retrieval, human corrections (append-only `HumanReview`), and linking runs to load and project records through `subject`. Mock inference goes through `MockInferenceClient`, stored with `source="mock"` and shown with a visible **MOCK DATA** badge.

## Completion criteria

| Criterion | Status |
|---|---|
| Application architecture documented | ✅ |
| Database design documented | ✅ |
| API architecture documented | ✅ |
| Media-storage approach documented | ✅ |
| Role and organisation model documented | ✅ |
| Frontend/backend folder structure established | ✅ (placeholders) |
| Local Mac development requirements documented | ✅ |
| AI integration expectations documented | ✅ (draft contract; evolving shared reference) |
| No full application implementation started | ✅ (no application code written) |

## Open items going into Phase 1

1. **Inference contract inputs from the AI workstream** (`API_CONTRACTS.md` §4): mask encoding, sync vs async transport, composition basis, and taxonomy v0. The draft is a working reference until these are settled.
2. **Proposed decisions D-006 to D-013** stay Proposed and serve as the working defaults. Either workstream can revise them in `DECISIONS.md`.
3. **Open product questions** (`CONTEXT.md`): jurisdiction and standards, first customer type, composition basis, photo privacy and retention.

## Recommended Phase 1 (walking skeleton)

1. `infrastructure/docker-compose.yml` + `.env.example` (postgres, minio + CORS init, mailpit).
2. Backend scaffold: config, db, tenancy context, error handling, logging, health check. Then an Alembic baseline for identity, site, project, incoming_load, media_asset, model_run, prediction, human_review and audit_event.
3. Auth (session, CSRF, Argon2), organisations, memberships, permission mapping, plus cross-tenant tests.
4. Media upload intents, completion and thumbnail job.
5. `ModelRun` job lifecycle with the worker and `MockInferenceClient`. Draft `contracts/inference/v1` schemas and examples together with Anika.
6. Frontend scaffold: shell, login, org switcher, projects, loads, uploader, and an inspection viewer with canvas overlays on mock data.
7. GitHub Actions: lint, type-check, unit, integration and contract tests.

Out of scope for Phase 1: real inference, passports, processing, lab and dispatch entities, hosting.
