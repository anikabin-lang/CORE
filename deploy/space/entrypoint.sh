#!/bin/sh
# One container: PostgreSQL 18 (started here, as a superuser the schema bootstrap can use), the
# model service (127.0.0.1:8100, fetches and verifies the pinned DINOv2 backbone on first
# start), then the job worker and the API through the backend's own entrypoint. Nothing
# restarts a process that dies: this is a single-instance demo.
set -eu

PGBIN=/usr/lib/postgresql/18/bin
PGDATA=/home/core/pgdata
export POSTGRES_HOST=127.0.0.1 POSTGRES_USER="${POSTGRES_USER:-core}" POSTGRES_DB="${POSTGRES_DB:-core}"
: "${POSTGRES_PASSWORD:?set POSTGRES_PASSWORD}"
if [ ! -s "$PGDATA/PG_VERSION" ]; then
  umask 077
  printf '%s' "$POSTGRES_PASSWORD" > /tmp/pgpw
  "$PGBIN/initdb" -D "$PGDATA" -U "$POSTGRES_USER" --pwfile=/tmp/pgpw --auth=scram-sha-256 -E UTF8 >/dev/null
  rm -f /tmp/pgpw
fi
"$PGBIN/pg_ctl" -D "$PGDATA" -w -l /tmp/postgres.log \
  -o "-c listen_addresses=127.0.0.1 -c unix_socket_directories=/tmp" start
PGPASSWORD="$POSTGRES_PASSWORD" "$PGBIN/createdb" -h 127.0.0.1 -U "$POSTGRES_USER" "$POSTGRES_DB" 2>/dev/null || true

export INFERENCE_URL="${INFERENCE_URL:-http://127.0.0.1:8100}"
# The model service may only fetch media from the storage origin the API signs URLs for.
export CORE_INFERENCE_MEDIA_ORIGINS="${CORE_INFERENCE_MEDIA_ORIGINS:-${S3_ENDPOINT_URL:?set S3_ENDPOINT_URL}}"

(cd /srv/ml && exec /srv/serve-venv/bin/python -m serving) &

exec /srv/backend/docker-entrypoint.sh
