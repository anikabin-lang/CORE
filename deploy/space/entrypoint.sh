#!/bin/sh
# One container, three processes: the model service (127.0.0.1:8100, fetches and verifies the
# pinned DINOv2 backbone on first start), then the job worker and the API through the
# backend's own entrypoint. Nothing restarts a process that dies: this is a single-instance
# demo; use separate services for anything more.
set -eu

export INFERENCE_URL="${INFERENCE_URL:-http://127.0.0.1:8100}"
# The model service may only fetch media from the storage origin the API signs URLs for.
export CORE_INFERENCE_MEDIA_ORIGINS="${CORE_INFERENCE_MEDIA_ORIGINS:-${S3_ENDPOINT_URL:?set S3_ENDPOINT_URL}}"

(cd /srv/ml && exec /srv/serve-venv/bin/python -m serving) &

exec /srv/backend/docker-entrypoint.sh
