# Build from the repository root:  docker build -f backend/Dockerfile -t core-api .
FROM ghcr.io/astral-sh/uv:python3.14-bookworm-slim AS runtime

ENV UV_COMPILE_BYTECODE=1 \
    UV_PROJECT_ENVIRONMENT=/srv/backend/.venv \
    UV_LINK_MODE=copy \
    PYTHONUNBUFFERED=1 \
    APP_ENV=production \
    API_HOST=0.0.0.0

WORKDIR /srv

# FFmpeg and ffprobe: the worker extracts frames from uploaded video.
RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg \
    && rm -rf /var/lib/apt/lists/*

# Dependencies first, so code changes do not reinstall them.
COPY backend/pyproject.toml backend/uv.lock backend/
RUN cd backend && uv sync --frozen --no-dev --no-install-project

COPY backend/app backend/app
COPY database database
# The inference contract (models.json, taxonomy.json) is read at run time (D-046).
COPY contracts contracts
COPY backend/docker-entrypoint.sh /usr/local/bin/docker-entrypoint.sh

# The API never runs as root.
RUN useradd --system --uid 10001 --no-create-home core \
    && chmod +x /usr/local/bin/docker-entrypoint.sh \
    && chown -R core /srv
USER core

WORKDIR /srv/backend
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s --start-period=20s \
    CMD python -c "import urllib.request,os;urllib.request.urlopen('http://127.0.0.1:'+os.environ.get('API_PORT','8000')+'/healthz',timeout=2)"
ENTRYPOINT ["docker-entrypoint.sh"]
