# Team Workstreams

## Ownership

| Area | Owner | Paths |
|---|---|---|
| AI and data | **Krish** | `ml/`, `datasets/`, `scripts/ai/`, `docs/03-ai-and-data/`, ML-specific tests (`ml/tests/`) and documentation |
| Application | **Anika** | `frontend/`, `backend/`, `database/`, `infrastructure/`, `tests/`, `docs/02-architecture/`, `docs/04-development/` |
| Shared | Both | Root docs (`README.md`, `CONTEXT.md`, `AGENTS.md`, `CLAUDE.md`, `DECISIONS.md`, `ROADMAP.md`, `STATUS.md`, this file), `docs/01-product/`, `docs/phase-reports/`, `contracts/` |

## The seam between workstreams

The two workstreams meet at the **inference contract** in `contracts/inference/`:

- The AI workstream owns the material taxonomy, model internals and the inference service implementation.
- The application workstream owns jobs, storage, persistence, review workflow and UI.
- Both own the request and result schemas. They are an **evolving shared reference**: either workstream can change them by updating the schema and its version and noting the change in `DECISIONS.md`.

See [`docs/02-architecture/API_CONTRACTS.md`](docs/02-architecture/API_CONTRACTS.md) §4.

## Working agreement

- Both work directly on `main` with normal commits and pushes. There are no feature branches and no mandatory approval step.
- Pull before starting work (`git pull --rebase`). Keep commits small and focused.
- Don't change files in the other workstream's paths unless the work needs a shared change. If it does, keep the change minimal and say so in the commit message.
- Record decisions that affect both workstreams in `DECISIONS.md`.
- Update `STATUS.md` at the end of each phase, or when something blocks.

## Development environments

- Anika: macOS (Apple Silicon assumed), Antigravity IDE + Claude Code.
- Krish: Windows, Claude Code.

Because the team uses both platforms, line endings are normalised to LF through `.gitattributes`. Scripts must be POSIX shell or Python, not platform-specific.
