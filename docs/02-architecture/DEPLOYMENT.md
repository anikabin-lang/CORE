# Deployment

**Owner:** Application workstream · **Status:** Phase 0B outline. Nothing is deployed yet, and the hosting provider has **not** been chosen.

## 1. Environments

| Environment | Purpose | When |
|---|---|---|
| `local` | Development on each laptop with Docker Compose | Phase 1 |
| `staging` | Shared demo and integration with the real inference service | Phase 3 |
| `production` | Real organisations and data | After MVP validation |

## 2. Deployable units

| Unit | Image | Notes |
|---|---|---|
| `api` | `backend/` Dockerfile, `uvicorn app.main:app` | Stateless, horizontally scalable |
| `worker` | Same image, `python -m app.worker` | One or more replicas; jobs use SKIP LOCKED |
| `frontend` | Static build (`vite build`) | Served by CDN/static host, or by the API's reverse proxy |
| `inference` | Built by the AI workstream from `ml/` | GPU or CPU; private network; separate scaling |
| `postgres` | Managed Postgres 16 | Daily backups and point-in-time recovery in production |
| `object storage` | Managed S3-compatible bucket | Versioning on |

The frontend and API are served from **one origin** (`/` for static files, `/api` for the API). This keeps cookies `SameSite=Lax` and avoids CORS for the API.

## 3. Local (Phase 1)

`infrastructure/docker-compose.yml` will run: `postgres`, `minio` (+ a bucket-init job), `mailpit`, `api`, `worker` and optionally `frontend` (or run Vite on the host for faster reloads). The inference service is **not** part of the default local stack. The backend uses the mock adapter unless `INFERENCE_ADAPTER=http` and `INFERENCE_URL` are set. See `docs/04-development/LOCAL_SETUP.md`.

## 4. Hosting options (decision deferred to Phase 3)

| Option | Fit |
|---|---|
| AWS (ECS Fargate + RDS + S3, GPU on EC2/SageMaker for inference) | Most flexible; more operations work |
| A container PaaS (e.g. Fly.io, Render, Railway) + managed Postgres + S3-compatible storage, inference on a GPU host | Fastest to start; check GPU and data-residency options |
| GCP (Cloud Run + Cloud SQL + GCS, GPU on Cloud Run/GKE) | Good serverless fit; signed-URL code is S3-compatible-agnostic through the adapter |

Criteria: data-residency requirements (open question in `CONTEXT.md`), GPU availability for inference, cost at low volume and the team's operational capacity. The choice is recorded in `DECISIONS.md`.

## 5. Configuration

The twelve-factor approach: all configuration comes from environment variables, and `.env.example` documents every variable. Key variables:

```text
DATABASE_URL
S3_ENDPOINT_URL  S3_BUCKET  S3_ACCESS_KEY_ID  S3_SECRET_ACCESS_KEY  S3_REGION
SESSION_SECRET  SESSION_IDLE_MINUTES  SESSION_MAX_DAYS
INFERENCE_ADAPTER=mock|http  INFERENCE_URL  INFERENCE_API_TOKEN  INFERENCE_TIMEOUT_S
MEDIA_MAX_IMAGE_MB  MEDIA_MAX_VIDEO_MB
APP_ENV=local|staging|production  LOG_LEVEL
```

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
