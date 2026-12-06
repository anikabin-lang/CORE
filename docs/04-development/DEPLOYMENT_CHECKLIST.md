# Deployment checklist (hosted demo)

The browser talks to **one origin**: the static site proxies `/api/*` to the API, so the session and
CSRF cookies stay first-party and no CORS is needed (see `docs/02-architecture/DEPLOYMENT.md`).

| Part | Where | Config in this repository |
|---|---|---|
| Static site (Vite build) | Vercel | `frontend/vercel.json` |
| API, worker, model service and PostgreSQL 18 | One container on a Hugging Face Space (Docker SDK, CPU) | `deploy/space/` |
| Object storage | An S3-compatible bucket that accepts browser PUTs (CORS) and presigned multipart uploads | `S3_*` variables |

The container runs PostgreSQL itself because the schema bootstrap needs a superuser, which managed databases
rarely give. **Its disk is not persistent**: when the Space restarts, the database starts empty. Photographs stay in the bucket.
A free Space sleeps after a period without traffic, and the first request afterwards waits for the container and the model
to start (minutes).

## Steps

1. Create the bucket (private) and an access key. Apply the CORS rule from `infrastructure/s3/init_bucket.py` for the site origin.
2. Create a Space with the Docker SDK. Put `deploy/space/Dockerfile` and `deploy/space/README.md` (as `README.md`) in it. Set the build argument `REPO_URL` to this repository. Add the secrets and variables: `POSTGRES_PASSWORD`, `CORE_APP_PASSWORD`, `CORE_MIGRATOR_PASSWORD`, `SESSION_SECRET`, the `S3_*` values, `PUBLIC_APP_URL`, `PUBLIC_REGISTRATION_ENABLED=true`.
3. When the Space is running, replace `YOUR-CORE-API.onrender.com` in `frontend/vercel.json` with the Space's address and deploy `frontend/` to Vercel.
4. Set `PUBLIC_APP_URL` on the Space to the site's address and restart it.
5. Check: `GET <site>/api/v1/docs` loads, and the response headers contain `Content-Security-Policy` and `Strict-Transport-Security`.
6. Register an account on the site, create a load, upload a photograph and start an analysis.

## Verified locally

- The production build (`pnpm build`) loads under the exact Content Security Policy from `vercel.json` with no console violations (checked in a browser against a static server that adds the same headers).

## Check these before choosing a host

- **Superuser access.** The first start runs `python -m app.admin.bootstrap`, which refuses to run unless it is a PostgreSQL **superuser**: it creates the `core_migrator` role with `BYPASSRLS` and the restricted `core_app` role. The Space image therefore runs its own PostgreSQL 18. With an external database, run the bootstrap once as its administrator and start the API with `RUN_MIGRATIONS=false`.
- **PostgreSQL 18.** The schema is developed against 18. Check that the host offers it.
- **Worker.** Photographs are processed and model runs executed by a background worker. The image starts it next to the API (`RUN_WORKER=true`, the default) so a demo fits one instance. Nothing restarts it if it dies; for anything real, run it as its own service with `RUN_WORKER=false` on the API.
- **Rate limits and proxies.** Login and registration limits count per client address. Behind the static site's proxy, set `TRUSTED_PROXY_CIDRS` so the real client address is used, otherwise all visitors share one bucket and can lock each other out. After deploying, register two accounts from different networks to confirm.

## What is not tested here

- The Docker image build and the container entrypoint have **not been run yet**: the build machine had no working Docker daemon. The `image` job in `.github/workflows/backend.yml` builds the image on every push, so the first CI run is the first test.
- Integration tests were last run on the source repository before the hardening changes and before the self-registration commits (migration `0009`); they run in CI on this repository.
- The model service. Every analysis needs `ml/serving` running with PyTorch and the DINOv2 backbone (about 88 MB, fetched and hash-checked at start-up) on a host with enough memory; without it, analyses fail with a clear error. See `ml/README.md`.
