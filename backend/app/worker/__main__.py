"""``uv run python -m app.worker``: run the background worker until SIGINT/SIGTERM.

Connects as ``core_app`` (like the API) and refuses to start as a role that
would bypass row-level security.
"""

from __future__ import annotations

import asyncio
import signal
import sys

from app.core.config import load_settings
from app.core.db import Database
from app.core.logging import configure_logging, get_logger
from app.core.storage import ObjectStorage
from app.worker.handlers import build_handlers
from app.worker.loop import Worker, WorkerConfig


async def _main() -> int:
    settings = load_settings()
    configure_logging(settings.log_level, settings.log_format)
    log = get_logger("app.worker")
    db = Database.from_settings(settings, application_name="core-worker")
    try:
        problems = await db.role_problems()
        if problems:
            log.error("worker.unsafe_database_role", problems=problems)
            return 1
        storage = ObjectStorage.from_settings(settings)
        if storage is None:
            log.warning("worker.storage_not_configured")
        handlers = build_handlers(db, settings, storage)
        stop = asyncio.Event()
        _install_signal_handlers(stop)
        await Worker(db, WorkerConfig.from_settings(settings), handlers).run(stop)
        return 0
    finally:
        await db.dispose()


def _install_signal_handlers(stop: asyncio.Event) -> None:
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop.set)
        except NotImplementedError:  # Windows: no loop signal handlers
            signal.signal(sig, lambda *_: loop.call_soon_threadsafe(stop.set))


def main() -> None:
    sys.exit(asyncio.run(_main()))


if __name__ == "__main__":
    main()
