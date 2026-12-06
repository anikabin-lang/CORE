# AGENTS.md — Rules for AI Coding Agents

This file applies to any AI coding agent (Claude Code, Antigravity agents, Codex, etc.) working in this repository.

## Before you change anything

1. Read `CONTEXT.md`, `TEAM_WORKSTREAMS.md`, `STATUS.md` and the relevant section of `DECISIONS.md`.
2. Find out which workstream the task belongs to and stay inside that workstream's paths.
3. Check the current phase in `ROADMAP.md`. Don't build features from a later phase.

## Ownership boundaries

| Workstream | Paths |
|---|---|
| Application | `frontend/`, `backend/`, `database/`, `infrastructure/`, `tests/`, `docs/02-architecture/`, `docs/04-development/` |
| AI and data | `ml/`, `datasets/`, `scripts/ai/`, `docs/03-ai-and-data/` |
| Shared | root `*.md`, `docs/01-product/`, `docs/phase-reports/`, `contracts/` |

Don't edit another workstream's paths unless the task requires a shared change. If it does, keep the change minimal and write `shared change:` in the commit message.

## Product rules (do not reinterpret)

- AI predictions cannot be changed once written. Human decisions are stored in `HumanReview` (D-003).
- The application only uses the versioned inference contract in `contracts/inference/`. It never depends on model internals (D-004).
- Every prediction comes from the model service (`source: "live"`). The application ships no simulated AI output; the only test double, `FakeInferenceClient`, lives under `backend/tests/` (D-050).
- Every tenant-owned query must be scoped by `organization_id` (D-011).
- Keep the UI plain and functional. Don't add 3D, decorative animation or a final visual identity until the roadmap says so.

## Engineering conventions

- Proposed stack: see D-006 to D-010. Don't add new frameworks, services or infrastructure without a `DECISIONS.md` entry.
- Line endings are LF. Scripts are POSIX shell or Python and must work on macOS and Windows (Git Bash).
- Never commit secrets, `.env` files, raw datasets, model weights or customer media.
- Schema changes go through Alembic migrations in `database/migrations/`. Never edit an applied migration.
- Changing `contracts/` needs a version bump and a `DECISIONS.md` entry.

## Git

- Work on `main`, commit small and pull with `--rebase` before pushing.
- Commit messages are imperative and short, with a scope prefix where helpful: `backend: add project service`, `docs: database plan`.
