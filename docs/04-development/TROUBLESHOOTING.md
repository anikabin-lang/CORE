# Troubleshooting

**Owner:** Application workstream. Add entries as problems come up, in the format: symptom → cause → fix.

## Docker / Compose

**Port 5432 already in use**
Cause: a Homebrew Postgres (`brew services`) or Postgres.app is running.
Fix: `brew services stop postgresql@16`, or change the host port in `infrastructure/.env` (`POSTGRES_PORT=5433`) and `DATABASE_URL`.

**Containers slow or crashing on Apple Silicon**
Cause: an amd64-only image is running under emulation.
Fix: use multi-arch images (official `postgres`, `minio/minio`, `axllent/mailpit` are all arm64). Check with `docker image inspect <img> --format '{{.Architecture}}'`.

**`docker compose` not found**
Fix: use Docker Desktop ≥ 4.x or OrbStack (both include Compose v2). The command is `docker compose`, not `docker-compose`.

## Uploads / MinIO

**Browser upload fails with a CORS error**
Cause: the MinIO bucket CORS doesn't allow the frontend origin.
Fix: the bucket-init job in Compose sets CORS for `http://localhost:5173`. Re-run it with `docker compose run --rm minio-init`.

**Presigned URL returns `SignatureDoesNotMatch`**
Cause: the URL was signed for a host (e.g. `minio:9000`) that differs from the one the browser uses (`localhost:9000`), or the `Content-Type` header differs from the signed one.
Fix: set `S3_PUBLIC_ENDPOINT_URL=http://localhost:9000` for signing browser URLs, and send exactly the headers returned by the upload intent.

**Inference service can't fetch media**
Cause: signed URLs point at `localhost`, which inside another container means that container.
Fix: sign inference URLs with `S3_INTERNAL_ENDPOINT_URL=http://minio:9000` and put both services on the same Compose network.

**iPhone photos (HEIC) don't display**
Cause: most browsers can't render HEIC.
Fix: the worker converts to JPEG on upload completion. Make sure `pillow-heif` is installed and the thumbnail job ran.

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
