# CLAUDE.md

Claude Code: follow [`AGENTS.md`](AGENTS.md). It is the source of truth for rules in this repository. Key points:

- **Product:** CORE is a construction material intelligence and recovery platform. See `CONTEXT.md`. Don't redesign or reinterpret it.
- **Phase:** check `STATUS.md` and `ROADMAP.md`, and don't implement work from a later phase.
- **Ownership:** Anika owns `frontend/ backend/ database/ infrastructure/ tests/` and app docs. Anika also owns `ml/ datasets/ scripts/ai/ docs/03-ai-and-data/`. `contracts/` and root docs are shared.
- **Invariants:** predictions are never edited after they are written (human reviews are separate), the app depends only on `contracts/inference/vN`, predictions come only from the model service (no simulated AI output ships), and every query is organisation-scoped.
- **Decisions:** any new framework, service or contract change needs a `DECISIONS.md` entry.
- **Git:** work directly on `main`, use small commits and `git pull --rebase` before pushing.
- **Files:** don't dump large files. Read line ranges or grep instead.
- **Platforms:** the team uses macOS and Windows. Use LF line endings and portable scripts.
