# Local Setup

**Owner:** Application workstream · **Status:** Phase 1.1. Infrastructure (§4, Task 01) and the backend skeleton (§5, Task 02) work now. Migrations, seed data, the worker and the frontend come in later Phase 1.1 tasks.

Targets: **macOS on Apple Silicon** (Anika) and **Windows 11 with Docker Desktop + Git Bash** (Anika, §7).

## 1. Required tools

Versions were checked against the official release pages on 2026-12-03 (D-006 to D-009).

| Tool | Version | Install (macOS) |
|---|---|---|
| Homebrew | latest | https://brew.sh |
| Git | ≥ 2.40 | `brew install git` |
| Docker runtime | Docker Desktop (Compose v2) **or** OrbStack | Docker Desktop, or `brew install --cask orbstack` |
| uv | current | `brew install uv` |
| Python | 3.14 (uv uses an installed 3.14 or downloads one) | `uv python install 3.14` |
| Node.js | 24 LTS | `brew install fnm` then `fnm install 24` (the repo will pin it with `.nvmrc`) |
| pnpm | 12.x | `corepack enable`, then use the version in `package.json#packageManager` (Node 24 still bundles corepack) |
| PostgreSQL client (optional) | 18 | `brew install libpq` (for `psql`) |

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
cp infrastructure/.env.example infrastructure/.env
```

Fill in the blank values in `infrastructure/.env`: `POSTGRES_PASSWORD`, `CORE_APP_PASSWORD`, `CORE_MIGRATOR_PASSWORD`, `S3_ACCESS_KEY_ID` and `S3_SECRET_ACCESS_KEY`. They are local-only random strings, for example from `python3 -c "import secrets; print(secrets.token_hex(16))"`. `.env` is git-ignored. Never commit it.

**Existing clones:** if your `.env` was created before Task 03, add `CORE_APP_PASSWORD` and `CORE_MIGRATOR_PASSWORD` (random strings), then run the bootstrap and `alembic upgrade head` (§5). Without them the API reports `database_not_configured` and local integration tests are skipped.

If port 5432 or 8333 is already used on your machine, change `POSTGRES_PORT` or `S3_PORT` in `.env`. If you change `S3_PORT`, also change `S3_ENDPOINT_URL` and `S3_PUBLIC_ENDPOINT_URL`.

## 4. Infrastructure (works now)

```bash
# start postgres (18) and s3 (SeaweedFS), create the bucket and CORS,
# then run all environment and S3 compatibility checks
sh infrastructure/scripts/check-local-env.sh

# or manage the stack directly
docker compose -f infrastructure/docker-compose.yml up -d postgres s3
docker compose -f infrastructure/docker-compose.yml run --rm s3-init
docker compose -f infrastructure/docker-compose.yml down        # keep data
docker compose -f infrastructure/docker-compose.yml down -v     # delete local data
```

| Service | Address |
|---|---|
| Postgres | `localhost:${POSTGRES_PORT}` (default 5432), db/user `core`, password from `.env` |
| S3 API | `http://localhost:8333` from the host, `http://s3:8333` from containers |

`check-local-env.sh` prints `[PASS]`, `[WARN]` or `[FAIL]` per check and exits non-zero if an essential check fails. What it checks:

- PostgreSQL major version 18;
- containers running on the native CPU architecture;
- amd64 and arm64 manifests for every image;
- bucket and CORS initialisation;
- CORS preflight for allowed and unlisted origins;
- presigned PUT with a signed `Content-Type` (and rejection of a different type);
- `HEAD` content length;
- presigned GET from the host;
- host-bound signatures;
- multipart create, presigned upload part, complete and abort;
- presigned GET from a second container through the internal endpoint.

The browser part is simulated with HTTP requests that carry `Origin` headers. A real-browser upload is checked when the frontend uploader exists.

## 5. Backend (works now) and frontend (later)

```bash
cd backend
uv sync                              # Python 3.14 + locked dependencies

# database roles and schema (superuser, once; safe to re-run), then migrations (core_migrator)
uv run python -m app.admin.bootstrap
uv run alembic -c ../database/alembic.ini upgrade head

uv run python -m app                 # API on http://127.0.0.1:8000, connects as core_app
curl http://127.0.0.1:8000/healthz   # {"status":"ok"}
curl http://127.0.0.1:8000/readyz    # {"status":"ready",...}; 503 if the role could bypass RLS

uv run python -m app.worker          # background worker, as core_app; Ctrl+C stops it gracefully

# checks, as in CI
uv run ruff check . && uv run ruff format --check . && uv run mypy && uv run pytest
```

The backend reads the PostgreSQL settings from `infrastructure/.env`, so no second copy of any password is needed. Three identities are used: the Compose superuser (`POSTGRES_USER`) only for the bootstrap, `core_migrator` for Alembic, and `core_app` for the API and the worker. See `backend/README.md`.

**Upgrading to migration `0004` (job queue, Task 06):** run the plain bootstrap again **before** `alembic upgrade head`. It makes `core_migrator` a member of `core_job_claimer` (`WITH INHERIT FALSE, SET TRUE`), which the migration needs to hand the claim function over; without it the migration stops with a hint. A plain bootstrap never changes existing passwords.

**The worker** (`uv run python -m app.worker`) has no job handlers yet, so it idles and logs `worker.no_handlers` until Task 07. It refuses to start as a role that could bypass RLS. Settings, all optional, in `infrastructure/.env`:

| Setting | Default | Meaning |
|---|---|---|
| `WORKER_ID` | `<hostname>-<pid>` | Recorded on each execution |
| `WORKER_POLL_INTERVAL_S` | `2` | Wait between claims when the queue is empty |
| `WORKER_SHUTDOWN_GRACE_S` | `30` | On Ctrl+C/SIGTERM, how long the running job may finish before it is cancelled and re-queued |
| `JOB_LEASE_S` | `60` | Lease length (30–3600) |
| `JOB_HEARTBEAT_INTERVAL_S` | `20` | Must be below half the lease |
| `JOB_MAX_ATTEMPTS` | `3` | Default attempts for newly queued jobs (1–20) |
| `JOB_BACKOFF_BASE_S`, `JOB_BACKOFF_MAX_S` | `30`, `3600` | Retry delay: base × 2^(attempt−1), capped |

Integration tests use a separate database, `<POSTGRES_DB>_test` (`core_test`), which they drop and recreate on every run; they never touch `core`. Roles are cluster-wide, so the test database shares `core_app`/`core_migrator` with the development database, but test setup **never changes their passwords**. If a password in `.env` no longer matches the role, the tests fail with a hint. Changing a role password is an explicit step: `uv run python -m app.admin.bootstrap --rotate-passwords` (it affects every database on the server).

To sign in locally, create an organisation and its first admin with `uv run python -m app.admin.create_organization …` (see `backend/README.md`); it prints an invitation link, and accepting it sets the admin's password. There is no sign-up page.

Later Phase 1.1 tasks add the seed, the worker (`python -m app.worker`, Task 06) and the frontend (`pnpm install`, `pnpm gen:api`, `pnpm dev` on http://localhost:5173 proxying `/api` → `:8000`, Task 10).

## 6. Connecting to a real inference service (optional, Phase 2)

```bash
INFERENCE_ADAPTER=http
INFERENCE_URL=http://localhost:8100
```

The inference container must be on the Compose network, and it receives URLs signed for `S3_INTERNAL_ENDPOINT_URL` (`http://s3:8333`). See `TROUBLESHOOTING.md` → *Inference service can't fetch media*.

## 7. Windows (Anika): running the Task 01 checks

The Windows/AMD64 result is still **pending**. Please run the following once and send Anika the output.

1. **Docker Desktop** with the WSL2 backend, Compose v2 (`docker compose version`). Leave Docker Desktop running.
2. **Git for Windows** (provides Git Bash) and **uv**: in PowerShell, `powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"`, then open a new Git Bash window and check `uv --version`.
3. In **Git Bash**:

   ```bash
   cd /c/path/to/CORE            # your clone
   git pull --rebase
   cp infrastructure/.env.example infrastructure/.env
   # edit infrastructure/.env: fill POSTGRES_PASSWORD, CORE_APP_PASSWORD, CORE_MIGRATOR_PASSWORD,
   #   S3_ACCESS_KEY_ID, S3_SECRET_ACCESS_KEY
   # (any random strings; e.g. python -c "import secrets; print(secrets.token_hex(16))")
   sh infrastructure/scripts/check-local-env.sh 2>&1 | tee check-local-env-windows.log
   ```

4. Expected result: every line is `[PASS]`, including `postgres container runs natively on amd64` and `s3 container runs natively on amd64`. The last line should be `All essential checks passed on amd64.` Send `check-local-env-windows.log`. It contains no secrets, but delete the file afterwards rather than committing it.
5. If port 5432 is taken (a local PostgreSQL install, for example), set `POSTGRES_PORT=5433` in `.env` and run it again.

Notes for Windows:

- `.gitattributes` enforces LF line endings, so don't change `core.autocrlf` per file. If the script fails with `\r: command not found`, see `TROUBLESHOOTING.md`.
- The script sets `MSYS_NO_PATHCONV=1`, so Git Bash doesn't rewrite container paths.
- For speed, a clone inside the WSL filesystem (`\\wsl$\...`) is faster for bind mounts than one under `C:\`. Either works for these checks.
- `uv`, `fnm` and `pnpm` all support Windows. Use the same commands from Git Bash.
