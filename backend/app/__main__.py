"""Entry point: ``uv run python -m app`` starts the API with uvicorn."""

from __future__ import annotations

import uvicorn

from app.core.config import load_settings


def main() -> None:
    settings = load_settings()
    uvicorn.run(
        "app.main:create_app",
        factory=True,
        host=settings.api_host,
        port=settings.api_port,
        log_config=None,  # logging is configured by create_app (JSON via structlog)
        access_log=False,  # access lines come from RequestContextMiddleware
    )


if __name__ == "__main__":
    main()
