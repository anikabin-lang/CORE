# Deployment checklist (hosted demo)

The browser talks to **one origin**: the static site proxies `/api/*` to the API, so the session and
CSRF cookies stay first-party and no CORS is needed (see `docs/02-architecture/DEPLOYMENT.md`).

| Part | Where | Config in this repository |
|---|---|---|
| Static site (Vite build) | Vercel or Netlify | `frontend/vercel.json`, `frontend/netlify.toml` |
| API (FastAPI, Docker) | Render, Fly.io, Cloud Run or any container host | `backend/Dockerfile`, `render.yaml` |
| PostgreSQL 18 | Managed Postgres (check that the host offers version 18) | `database/` migrations run on start |
| Object storage | Any S3-compatible bucket | `S3_*` variables |

## Steps

1. Create the Postgres database and the S3 bucket (private; apply the CORS rule from `infrastructure/s3/init_bucket.py` for the site origin).
2. Deploy the API image. Set the variables listed in `render.yaml`. On first start the container creates the three database roles, runs the migrations and starts the API as the restricted `core_app` role.
3. Replace `YOUR-CORE-API.onrender.com` in `frontend/vercel.json` (or `netlify.toml`) with the API's address, then deploy the `frontend/` folder.
4. Set `PUBLIC_APP_URL` on the API to the site's address and redeploy it.
5. Check: `GET <site>/api/v1/docs` loads, `GET <site>/healthz` is not exposed publicly, and the response headers contain `Content-Security-Policy` and `Strict-Transport-Security`.
6. Register an account on the site; the first account creates its own organisation.

## Verified locally

- The production build (`pnpm build`) loads under the exact Content Security Policy from `vercel.json` with no console violations, including the WebGL landing page (checked in a browser against a static server that adds the same headers).

## Check these before choosing a host

- **Superuser access.** The first start runs `python -m app.admin.bootstrap`, which refuses to run unless it is a PostgreSQL **superuser**: it creates the `core_migrator` role with `BYPASSRLS` and the restricted `core_app` role. Most managed Postgres offerings do not give you a superuser, so use one that does, or run PostgreSQL 18 yourself (a container with a persistent disk on Render, Fly.io, a VM). With a non-superuser database the bootstrap would have to be run once by the provider's admin and the container started with `RUN_MIGRATIONS=false`.
- **PostgreSQL 18.** The schema is developed against 18. Check that the host offers it.
- **Worker.** Photographs are processed and model runs executed by a background worker. The image starts it next to the API (`RUN_WORKER=true`, the default) so a demo fits one instance. Nothing restarts it if it dies; for anything real, run it as its own service with `RUN_WORKER=false` on the API.
- **Rate limits and proxies.** Login and registration limits count per client address. Behind the static site's proxy, set `TRUSTED_PROXY_CIDRS` so the real client address is used, otherwise all visitors share one bucket and can lock each other out. After deploying, register two accounts from different networks to confirm.

## What is not tested here

- The Docker image build and the container entrypoint have **not been run yet**: the build machine had no working Docker daemon. The `image` job in `.github/workflows/backend.yml` builds the image on every push, so the first CI run is the first test.
- Integration tests were last run on the source repository before the hardening changes and before the self-registration commits (migration `0009`); they run in CI on this repository.
- The model service. Every analysis needs `ml/serving` running with PyTorch and the DINOv2 backbone (about 88 MB, fetched and hash-checked at start-up) on a host with enough memory; without it, analyses fail with a clear error. See `ml/README.md`.
