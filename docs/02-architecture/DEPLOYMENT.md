# Deployment

**Owner:** Application workstream · **Status:** revised 2026-12-07. The competition deployment is live on free tiers (§4); a production host is still to be chosen. The local stack exists (Phase 1.1, Task 01).

## 1. Environments

| Environment | Purpose | When |
|---|---|---|
| `local` | Development on each laptop with Docker Compose | Phase 1.1 |
| `staging` | Shared demo and integration with the real inference service | Phase 3 |
| `production` | Real organisations and data | After MVP validation |

## 2. Deployable units

| Unit | Image | Notes |
|---|---|---|
| `api` | `backend/` Dockerfile, `uvicorn app.main:app` | Stateless, horizontally scalable |
| `worker` | Same image, `python -m app.worker` | One or more replicas; jobs use SKIP LOCKED |
| `frontend` | Static build (`vite build`) | Served by CDN/static host, or by the API's reverse proxy |
| `inference` | Built by the AI workstream from `ml/` | GPU or CPU; private network; separate scaling |
| `postgres` | Managed PostgreSQL 18 (17 supported, D-052) | Daily backups and point-in-time recovery in production |
| `object storage` | Managed S3-compatible bucket (SeaweedFS locally) | Versioning on |

The frontend and API are served from **one origin** (`/` for static files, `/api` for the API). This keeps cookies `SameSite=Lax` and avoids CORS for the API.

## 3. Local (Phase 1.1)

`infrastructure/docker-compose.yml` (Compose project `core-local`) runs `postgres` (PostgreSQL 18), `s3` (SeaweedFS) and the one-shot `s3-init`, which sets up the bucket and CORS. An `s3-tools` container is available for checks. `api` and `worker` are added in later Phase 1.1 tasks. Vite runs on the host. Mailpit is optional; invitation emails can go to the console. The inference service is **not** part of the default local stack. Analyses need `ml/serving` running; the API and worker reach it at `INFERENCE_URL`. See `docs/04-development/LOCAL_SETUP.md`.

## 4. The live deployment (competition, free tiers)

| Unit | Host | Notes |
|---|---|---|
| `frontend` | Vercel project `core-app`, Root Directory `frontend` | `frontend/vercel.json` rewrites `/api/*` to the API, so the browser sees one origin |
| `api` + `worker` | Render free web service `core-api` (Singapore), `backend/Dockerfile` | One container: bootstrap, migrations, the worker, then the API (`backend/docker-entrypoint.sh`). 512 MB; sleeps after 15 minutes idle |
| `inference` | Vercel project `core-model`: the ONNX serverless function (D-051) | Synchronous; `CORE_INFERENCE_MEDIA_ORIGINS` is the storage origin; `CORE_INFERENCE_TOKEN` guards it (D-054) |
| `postgres` | Supabase (PostgreSQL 17, `ap-southeast-1`), session pooler | Bootstrapped as the project's `postgres` role, which is not a superuser (D-052) |
| `object storage` | Supabase Storage, private bucket `core-media`, S3 protocol | Browser uploads use presigned URLs |

**Deploying.** None of the three services deploys automatically from `main`:

1. Frontend: `python infrastructure/deploy/stage.py frontend OUT`, then `npx vercel deploy OUT --prod` with `OUT/.vercel` linked to `core-app`.
2. Model: export once (`cd ml && python -m serving.export_onnx DIR`), then `python infrastructure/deploy/stage.py model OUT --onnx DIR/model.onnx` and `npx vercel deploy OUT --prod` linked to `core-model`. The script refuses an ONNX file whose hash differs from `onnx.json`.
3. API and worker: Render dashboard → *Manual Deploy* → *Deploy latest commit*. Migrations run on start.

**Secrets** (`POSTGRES_PASSWORD`, `CORE_APP_PASSWORD`, `CORE_MIGRATOR_PASSWORD`, `DATABASE_URL`, `MIGRATION_DATABASE_URL`, `S3_ACCESS_KEY_ID`, `S3_SECRET_ACCESS_KEY`, `INFERENCE_API_TOKEN`) live only in the hosts' environment settings. Set `INFERENCE_API_TOKEN` on Render and the same value as `CORE_INFERENCE_TOKEN` on `core-model` together.

**Limits of the free tiers:** the API wakes in about 50 s after a quiet spell (`.github/workflows/keep-warm.yml` pings `/healthz` every 10 minutes so it rarely sleeps; one always-on service fits in the free 750 instance hours a month); video frame extraction may exceed 512 MB.

## 4a. Production hosting options (decision deferred to Phase 3)

| Option | Fit |
|---|---|
| AWS (ECS Fargate + RDS + S3, GPU on EC2/SageMaker for inference) | Most flexible; more operations work |
| A container PaaS (e.g. Fly.io, Render, Railway) + managed Postgres + S3-compatible storage, inference on a GPU host | Fastest to start; check GPU and data-residency options |
| GCP (Cloud Run + Cloud SQL + GCS, GPU on Cloud Run/GKE) | Good serverless fit; signed-URL code is S3-compatible-agnostic through the adapter |

Criteria: data residency (the first pilot is in Delhi-NCR, D-014; Indian regions such as AWS `ap-south-1` Mumbai or `ap-south-2` Hyderabad must be available if residency is required), GPU availability for inference, cost at low volume and the team's operational capacity. The choice is recorded in `DECISIONS.md`.

## 5. Configuration

The twelve-factor approach: all configuration comes from environment variables, and `.env.example` documents every variable. Key variables:

```text
DATABASE_URL (core_app)  MIGRATION_DATABASE_URL (core_migrator)
S3_ENDPOINT_URL  S3_PUBLIC_ENDPOINT_URL  S3_INTERNAL_ENDPOINT_URL  S3_ADDRESSING_STYLE
S3_BUCKET  S3_REGION  S3_ACCESS_KEY_ID  S3_SECRET_ACCESS_KEY  S3_CORS_ALLOWED_ORIGINS
SESSION_SECRET  SESSION_IDLE_MINUTES  SESSION_MAX_DAYS  SESSION_COOKIE_SECURE
PUBLIC_APP_URL  PUBLIC_REGISTRATION_ENABLED (default false; D-047)  TRUSTED_PROXY_CIDRS (default empty, D-047)
INFERENCE_URL  INFERENCE_API_TOKEN (D-054)  INFERENCE_TIMEOUT_S (default 60)
INFERENCE_MEDIA_URL_TTL_S  INFERENCE_CHUNK_SIZE  INFERENCE_RENDITION_MAX_PX
JOB_LEASE_SECONDS  JOB_MAX_ATTEMPTS
MEDIA_MAX_IMAGE_MB  MEDIA_MAX_VIDEO_MB
APP_ENV=local|staging|production  LOG_LEVEL
```

`PUBLIC_REGISTRATION_ENABLED` defaults to `false` in application configuration; local development (`infrastructure/.env`) and the competition deployment set `PUBLIC_REGISTRATION_ENABLED=true`, and setting it back to `false` disables self-registration without a code change. `TRUSTED_PROXY_CIDRS` defaults to empty (no forwarded headers trusted) until a hosting provider is selected.

Secrets come from the host's secret manager in hosted environments and are never committed.

## 6. CI/CD (proposed)

GitHub Actions, workflows in `.github/workflows/` (Phase 1):

- `backend.yml`: ruff, mypy, pytest (with a Postgres service container), Alembic upgrade check.
- `frontend.yml`: eslint, `tsc --noEmit`, vitest, build.
- `contracts.yml`: validate JSON Schemas and examples; run backend contract tests.
- `e2e.yml` (Phase 2): Playwright against the Compose stack.
- Deploy to staging on push to `main` once staging exists. Production deploys are manual.

## 7. Database migrations in deployment

`alembic upgrade head` runs as a one-off release step before new `api` and `worker` versions start. Migrations must stay backwards-compatible with the previous app version (expand, then contract).
