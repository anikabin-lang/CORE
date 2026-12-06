#!/bin/sh
# Prepare the database, then start the worker and the API. Safe to run on every start:
#   1. roles + schema (needs a PostgreSQL SUPERUSER: POSTGRES_USER / POSTGRES_PASSWORD)
#   2. migrations as core_migrator
#   3. the job worker (media renditions and model runs) in the background
#   4. the API as core_app (never a superuser) in the foreground
# Set RUN_MIGRATIONS=false to skip steps 1 and 2, and RUN_WORKER=false to skip step 3
# (for example when the worker runs as its own service).
# A single container keeps a small demo on one free instance; nothing restarts the worker
# if it dies, so use a separate worker service for anything real.
set -eu

PY=/srv/backend/.venv/bin
# Hosted platforms inject the listening port as PORT.
export API_PORT="${PORT:-${API_PORT:-8000}}"

if [ "${RUN_MIGRATIONS:-true}" = "true" ]; then
  "$PY/python" -m app.admin.bootstrap
  "$PY/alembic" -c ../database/alembic.ini upgrade head
fi

if [ "${RUN_WORKER:-true}" = "true" ]; then
  "$PY/python" -m app.worker &
fi

exec "$PY/python" -m app
