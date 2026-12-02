# Troubleshooting

**Owner:** Application workstream. Add entries as problems come up, in the format: symptom → cause → fix.

## Docker / Compose

**Port 5432 (or 8333) already in use**
Cause: another Postgres is running, such as Homebrew, Postgres.app or another project's container. Check with `lsof -nP -iTCP:5432 -sTCP:LISTEN` (macOS) or `docker ps`.
Fix: change the host port in `infrastructure/.env` (`POSTGRES_PORT=5435`) and in `DATABASE_URL`. For S3, change `S3_PORT`, `S3_ENDPOINT_URL` and `S3_PUBLIC_ENDPOINT_URL` together.

**An old `core` Compose project is still running**
Cause: an earlier local scaffold used the Compose project name `core` (container `core-postgres-1`). The current stack is named `core-local`, so the two don't interfere.
Fix: once you've confirmed nothing in it is needed, stop the old one with `docker stop core-postgres-1`. Its volume `core_core-postgres-data` stays until you remove it deliberately.

**`postgres` exits after upgrading from an older major version**
Cause: a data volume created by PostgreSQL 16 or 17 can't be opened by 18. The PostgreSQL 18 image also stores data under `/var/lib/postgresql/18/docker`, which is why the volume is mounted at `/var/lib/postgresql`.
Fix (local only): `docker compose -f infrastructure/docker-compose.yml down -v`, then start again, migrate and seed.

**Containers slow or crashing on Apple Silicon**
Cause: an amd64-only image is running under emulation.
Fix: use multi-arch images. `postgres:18.7`, `chrislusf/seaweedfs:4.56` and `ghcr.io/astral-sh/uv:python3.14-bookworm-slim` all publish arm64 and amd64. `check-local-env.sh` reports the architecture each container actually runs on (`uname -m` inside it). Tag inspection can show the default variant instead.

**`docker compose` not found**
Fix: use Docker Desktop ≥ 4.x or OrbStack (both include Compose v2). The command is `docker compose`, not `docker-compose`.

## Uploads / object storage (SeaweedFS)

**Browser upload fails with a CORS error**
Cause: the bucket CORS rule doesn't allow the frontend origin.
Fix: set `S3_CORS_ALLOWED_ORIGINS` in `infrastructure/.env`, then re-run `docker compose -f infrastructure/docker-compose.yml run --rm s3-init`.

**Presigned URL returns `SignatureDoesNotMatch`**
Cause: either the URL was signed for a host (e.g. `s3:8333`) that differs from the one the browser uses (`localhost:8333`), or the `Content-Type` header differs from the signed one. Signatures are host-bound; rewriting the host gives `403`.
Fix: sign browser URLs with `S3_PUBLIC_ENDPOINT_URL=http://localhost:8333`, and send exactly the headers returned by the upload intent.

**Inference service can't fetch media**
Cause: signed URLs point at `localhost`, which inside another container means that container.
Fix: sign inference URLs with `S3_INTERNAL_ENDPOINT_URL=http://s3:8333` and put both services on the same Compose network.

**Multipart upload completes in Python but fails in the browser**
Cause: the browser cannot read the `ETag` header of each part.
Fix: the CORS rule must expose `ETag`. `init_bucket.py` does this; re-run `s3-init`.

**`s3` service unhealthy**
Fix: `docker compose -f infrastructure/docker-compose.yml logs s3`. A common cause is blank `S3_ACCESS_KEY_ID` or `S3_SECRET_ACCESS_KEY` in `.env`. Compose stops with a "set … in infrastructure/.env" message.

**iPhone photos (HEIC) don't display**
Cause: most browsers can't render HEIC.
Fix: the worker converts to JPEG in the `media_rendition` job. Make sure `pillow-heif` is installed and the job ran.

## Backend

**`uv: command not found`** → `brew install uv`, then restart the shell.

**Alembic: `Can't locate revision`**
Cause: a local database was migrated from a revision that was later rewritten.
Fix (local only): `docker compose down -v` to reset volumes, then migrate and seed again. Never rewrite pushed migrations.

**Login works on the API docs page but not from the frontend**
Cause: the frontend calls `http://localhost:8000` directly (cross-origin), so the cookie is not sent.
Fix: call `/api` relative and let the Vite dev proxy forward to `:8000`.

## Frontend

**Generated API types are out of date** → start the backend, then run `pnpm gen:api`.

**`pnpm` version mismatch** → `corepack enable` and use the version in `package.json#packageManager`.

## Git / cross-platform

**Whole files show as changed after a pull on Windows**
Cause: line-ending conversion.
Fix: `.gitattributes` enforces LF. Run `git add --renormalize .` once and commit.

**Shell scripts fail with `\r: command not found`**
Cause: CRLF line endings. Fix: same as above, then make sure the editor saves files with LF.
