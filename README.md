# CORE

**Construction Material Intelligence & Recovery Platform**

CORE helps construction, demolition and material-recovery teams find out what reusable components a building contains before demolition (**pre-demolition**), and what materials an incoming C&D waste load contains (**post-demolition**). It records how those materials are recovered, processed, tested and dispatched, and gives the recovered output a traceable **material passport**.

AI inspection, meaning detection, segmentation and material-composition estimates from photos and video, is a core capability. People always review the AI output, and the platform keeps both the prediction and the human decision.

> **Status:** Phase 1.1 (walking skeleton), Tasks 01–02 done: local infrastructure (PostgreSQL 18 + SeaweedFS) and the backend skeleton. No domain models, migrations or frontend yet. See [`STATUS.md`](STATUS.md).

## Start here

| Read | For |
|---|---|
| [`CONTEXT.md`](CONTEXT.md) | What the product is, who it is for, glossary |
| [`TEAM_WORKSTREAMS.md`](TEAM_WORKSTREAMS.md) | Who owns which directories |
| [`ROADMAP.md`](ROADMAP.md) | Phases and what each one delivers |
| [`STATUS.md`](STATUS.md) | Where the project is right now |
| [`DECISIONS.md`](DECISIONS.md) | Decision log (accepted and proposed) |
| [`AGENTS.md`](AGENTS.md) / [`CLAUDE.md`](CLAUDE.md) | Rules for AI coding agents working in this repo |

## Repository map

```text
CORE/
├── docs/
│   ├── 01-product/          Product scope, users, workflows (shared)
│   ├── 02-architecture/     Application architecture (application workstream)
│   ├── 03-ai-and-data/      AI pipeline, datasets, taxonomy (AI workstream)
│   ├── 04-development/      Local setup, guidelines, testing (application workstream)
│   └── phase-reports/       Phase completion summaries
├── contracts/               Shared, versioned API/inference schemas (shared)
├── frontend/                Web client (application)
├── backend/                 API, domain logic, job worker (application)
├── database/                Migrations, seeds, schema docs (application)
├── infrastructure/          Docker Compose, deployment config (application)
├── tests/                   Cross-cutting end-to-end and contract tests (application)
├── ml/                      Models, training, inference service (AI)
├── datasets/                Dataset manifests and tooling, no raw data in git (AI)
└── scripts/ai/              AI utility scripts (AI)
```

## Team

- **Krish**: AI and data workstream (`ml/`, `datasets/`, `scripts/ai/`, `docs/03-ai-and-data/`).
- **Anika**: application workstream (`frontend/`, `backend/`, `database/`, `infrastructure/`, application docs).

Both work directly on `main`. See [`TEAM_WORKSTREAMS.md`](TEAM_WORKSTREAMS.md).
