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

**Frontend (Task 10):** `cd frontend && pnpm install && pnpm dev` (Node 24+, pnpm 12), then open http://localhost:5173 with the backend running on port 8000 (`uv run uvicorn --factory app.main:create_app --reload` from `backend/`; set `VITE_BACKEND_URL` to change the target). See `frontend/README.md`.

**Upgrading to migration `0007` (component inventory, Task 09):** run the plain bootstrap, then `alembic upgrade head`. Nothing else is needed.

**Upgrading to migration `0006` (model runs, Task 08):** run the plain bootstrap, then `alembic upgrade head`. The migration recreates `core.claim_next_job`, so `core_migrator` must still be a member of `core_job_claimer` (see `0004`). Inference is **mock** only: nothing needs configuring, but the worker's mock service fetches renditions through `S3_ENDPOINT_URL`, so it must be reachable from the host.

**Upgrading to migration `0005` (media uploads, Task 07):** run the plain bootstrap, then `alembic upgrade head`, as for every migration. Nothing else is needed.

**The worker** (`uv run python -m app.worker`) runs the media jobs: upload expiry and image renditions. Without `S3_*` settings it registers no handlers and logs `worker.storage_not_configured`. Run it while you upload, or pending uploads never expire and images stay `processing_status: queued`. It refuses to start as a role that could bypass RLS. Settings, all optional, in `infrastructure/.env`:

| Setting | Default | Meaning |
|---|---|---|
| `WORKER_ID` | `<hostname>-<pid>` | Recorded on each execution |
| `WORKER_POLL_INTERVAL_S` | `2` | Wait between claims when the queue is empty |
| `WORKER_SHUTDOWN_GRACE_S` | `30` | On Ctrl+C/SIGTERM, how long the running job may finish before it is cancelled and re-queued |
| `JOB_LEASE_S` | `60` | Lease length (30–3600) |
| `JOB_HEARTBEAT_INTERVAL_S` | `20` | Must be below half the lease |
| `JOB_MAX_ATTEMPTS` | `3` | Default attempts for newly queued jobs (1–20) |
| `JOB_BACKOFF_BASE_S`, `JOB_BACKOFF_MAX_S` | `30`, `3600` | Retry delay: base × 2^(attempt−1), capped |

**Media settings** (Task 07, D-026), all optional:

| Setting | Default | Meaning |
|---|---|---|
| `MEDIA_MAX_IMAGE_BYTES`, `MEDIA_MAX_VIDEO_BYTES`, `MEDIA_MAX_DOCUMENT_BYTES` | 25 MiB, 500 MiB, 25 MiB | Per-file limits |
| `MEDIA_MAX_FILES_PER_INTENT` | `20` | Files per upload-intent request |
| `MEDIA_UPLOAD_WINDOW_S` | `86400` | Upload window; afterwards the asset expires and its objects are removed |
| `MEDIA_UPLOAD_URL_TTL_S`, `MEDIA_DOWNLOAD_URL_TTL_S` | `900`, `600` | Lifetimes of signed upload and download URLs |
| `MEDIA_MULTIPART_THRESHOLD_BYTES`, `MEDIA_MULTIPART_PART_BYTES` | 16 MiB, 16 MiB | Multipart above the threshold, with parts of this size (at least 5 MiB) |
| `MEDIA_HEIC_ENABLED` | `true` | Accept and convert HEIC (see the licence note in D-026) |
| `MEDIA_PREVIEW_MAX_PX`, `MEDIA_THUMBNAIL_MAX_PX`, `MEDIA_JPEG_QUALITY` | `2048`, `512`, `85` | Renditions |
| `MEDIA_MAX_IMAGE_PIXELS` | `100000000` | Larger images fail with `image_too_large` |
| `S3_MAX_CONCURRENCY` | `8` | Concurrent S3 calls per process |
| `INFERENCE_ADAPTER` | `mock` | Only `mock` exists (D-027) |
| `INFERENCE_CHUNK_SIZE`, `INFERENCE_MAX_MEDIA_PER_RUN` | `8`, `200` | Media per inference request; media per run |
| `INFERENCE_MIN_CONFIDENCE` | `0.25` | Sent as a request option (part of the fingerprint) |
| `INFERENCE_MEDIA_URL_TTL_S` | `3600` | Lifetime of the signed rendition URLs sent to the service; re-signed on every dispatch |
| `INFERENCE_POLL_INTERVAL_S`, `INFERENCE_POLL_TIMEOUT_S` | `1.0`, `60` | Polling for a result inside one job attempt |
| `MOCK_INFERENCE_RETENTION_S`, `MOCK_INFERENCE_ASYNC` | `604800` (7 days), `true` | Mock service retention; answer `202` then `GET`, or answer at once |

**Media tests** use the bucket `<S3_BUCKET>-test` (`core-local-test`) on the Compose S3 server, which they create and empty. To use another bucket, set `CORE_TEST_S3_BUCKET`; its name must end in `-test`. They never touch `core-local`. Without the S3 server they are skipped locally, and they fail in CI.

Integration tests use a separate database, `<POSTGRES_DB>_test` (`core_test`), which they drop and recreate on every run; they never touch `core`. Roles are cluster-wide, so the test database shares `core_app`/`core_migrator` with the development database, but test setup **never changes their passwords**. If a password in `.env` no longer matches the role, the tests fail with a hint. Changing a role password is an explicit step: `uv run python -m app.admin.bootstrap --rotate-passwords` (it affects every database on the server).

To sign in locally, either enable `PUBLIC_REGISTRATION_ENABLED=true` in `infrastructure/.env` and register at `/register` (`D-047`), or create an organisation and its first admin with `uv run python -m app.admin.create_organization …` (see `backend/README.md`); it prints an invitation link, and accepting it sets the admin's password. Joining an existing organisation remains invitation-only.

Later Phase 1.1 tasks add the seed and the frontend (`pnpm install`, `pnpm gen:api`, `pnpm dev` on http://localhost:5173 proxying `/api` → `:8000`, Task 10).

## 6. Connecting to the local inference service (optional)

```bash
INFERENCE_ADAPTER=http                 # for the API and the worker; the default is the labelled mock
INFERENCE_URL=http://127.0.0.1:8100
```

The service runs on the host (`python -m serving` from `ml/`) and fetches media through URLs signed for `S3_ENDPOINT_URL`. It needs the model package outside Git. Full steps: [`INFERENCE_SERVICE.md`](../03-ai-and-data/INFERENCE_SERVICE.md). Run `alembic upgrade head` first (migration `0008`). An inference container on the Compose network is not built yet.

**Windows:** set `POSTGRES_HOST=127.0.0.1` and use `127.0.0.1` in the `S3_*_URL` values of `infrastructure/.env`; `localhost` waited about 2 s per connection on the tested machine.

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
