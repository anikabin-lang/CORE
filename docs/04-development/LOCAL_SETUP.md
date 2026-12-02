# Local Setup (macOS)

**Owner:** Application workstream · **Status:** Phase 0B. These are the requirements and the intended workflow. The commands in §4 become runnable in Phase 1, when the Compose file and app scaffolds exist.

Primary target: **macOS on Apple Silicon** (Anika). Windows/Git Bash notes are in §6 (Krish).

## 1. Required tools

| Tool | Version | Install (macOS) |
|---|---|---|
| Homebrew | latest | https://brew.sh |
| Git | ≥ 2.40 | `brew install git` |
| Docker runtime | Docker Desktop ≥ 4.30 **or** OrbStack | `brew install --cask orbstack` (lighter on Apple Silicon) or Docker Desktop |
| Python | 3.12 | managed by `uv`: `brew install uv` then `uv python install 3.12` |
| Node.js | 22 LTS | `brew install fnm` then `fnm install 22` (repo will pin with `.nvmrc`) |
| pnpm | 9.x | `corepack enable && corepack prepare pnpm@9 --activate` |
| PostgreSQL client (optional) | 16 | `brew install libpq` (for `psql`) |
| MinIO client (optional) | latest | `brew install minio/stable/mc` |

Editors: Antigravity IDE (or VS Code) with the Python, Ruff, ESLint and Prettier extensions. Claude Code reads `CLAUDE.md` automatically.

Hardware: 16 GB RAM is recommended. Give Docker at least 4 GB.

## 2. Clone

```bash
git clone https://github.com/anikabin-lang/CORE.git
cd CORE
git config pull.rebase true
```

## 3. Environment

```bash
cp infrastructure/.env.example infrastructure/.env     # Phase 1
```

Defaults in `.env.example` work for local use, with the mock inference adapter on.

## 4. Run the stack (Phase 1 target)

```bash
# infrastructure: postgres, minio, mailpit (+ api, worker)
docker compose -f infrastructure/docker-compose.yml up -d

# backend (if running on host instead of in compose)
cd backend
uv sync
uv run alembic -c ../database/alembic.ini upgrade head
uv run python -m app.seed            # demo org, users, mock runs
uv run uvicorn app.main:app --reload --port 8000
uv run python -m app.worker          # separate terminal

# frontend
cd frontend
pnpm install
pnpm gen:api                         # regenerate TS client from OpenAPI
pnpm dev                             # http://localhost:5173 (proxies /api → :8000)
```

| Service | URL |
|---|---|
| Frontend | http://localhost:5173 |
| API + docs | http://localhost:8000/api/v1/docs |
| MinIO console | http://localhost:9001 |
| Mailpit (emails) | http://localhost:8025 |
| Postgres | `localhost:5432` (user/pass/db `core`) |

## 5. Connecting to a real inference service (optional)

When the AI workstream has a local inference service running:

```bash
INFERENCE_ADAPTER=http
INFERENCE_URL=http://localhost:8100
```

MinIO URLs must be reachable from the inference container. See `TROUBLESHOOTING.md` → *Inference service can't fetch media*.

## 6. Notes for Windows (Git Bash)

- Use Docker Desktop with the WSL2 backend. `.gitattributes` enforces LF line endings, so don't change `core.autocrlf` behaviour per file.
- `uv`, `fnm` and `pnpm` all support Windows. Use the same commands from Git Bash.
