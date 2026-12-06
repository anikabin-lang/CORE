# CORE on one Hugging Face Space (Docker SDK): PostgreSQL 18, the API, the job worker and the
# model service in a single container, so the free CPU tier (about 16 GB of RAM) holds PyTorch
# and DINOv2. PostgreSQL runs here because the schema's bootstrap needs a superuser, which
# managed databases do not give. Its disk is not persistent: a restart starts empty.
#
# The Space repository holds only this file and README.md; the code is cloned at build time.
#   docker build -f deploy/space/Dockerfile --build-arg REPO_URL=https://github.com/<owner>/<repo>.git .
ARG REPO_URL
FROM ghcr.io/astral-sh/uv:python3.14-bookworm-slim

ARG REPO_URL
ARG REPO_REF=main

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/srv/backend/.venv \
    PYTHONUNBUFFERED=1 \
    APP_ENV=production \
    API_HOST=0.0.0.0 \
    PORT=7860 \
    CORE_DATA_ROOT=/home/core/core-data

# FFmpeg: the worker extracts frames from uploaded video. git: to fetch the code.
RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg git ca-certificates \
    && rm -rf /var/lib/apt/lists/*

RUN test -n "$REPO_URL" && git clone --depth 1 --branch "$REPO_REF" "$REPO_URL" /srv

# The API and the worker.
RUN cd /srv/backend && uv sync --frozen --no-dev --no-install-project

# The model service: CPU PyTorch (the CPU wheel, not the CUDA build PyPI serves on Linux).
RUN uv venv /srv/serve-venv --python 3.14 \
    && uv pip install --python /srv/serve-venv/bin/python --index-strategy unsafe-best-match \
        --index-url https://pypi.org/simple --extra-index-url https://download.pytorch.org/whl/cpu \
        -r /srv/ml/serving/requirements.txt

# Spaces run the container as uid 1000, never as root.
RUN useradd --uid 1000 --create-home core \
    && mkdir -p /home/core/core-data \
    && chmod +x /srv/deploy/space/entrypoint.sh \
    && chown -R core /srv /home/core
USER core

WORKDIR /srv/backend
EXPOSE 7860
ENTRYPOINT ["/srv/deploy/space/entrypoint.sh"]
