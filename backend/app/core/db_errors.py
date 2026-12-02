"""Turning expected PostgreSQL integrity errors into problem responses."""

from __future__ import annotations

from sqlalchemy.exc import DBAPIError


def sqlstate(exc: DBAPIError) -> str | None:
    orig = exc.orig
    return getattr(orig, "sqlstate", None) or getattr(orig, "pgcode", None)


def constraint_name(exc: DBAPIError) -> str | None:
    """The violated constraint, from the asyncpg exception behind SQLAlchemy's."""
    cause = getattr(exc.orig, "__cause__", None)
    name = getattr(cause, "constraint_name", None)
    return name if isinstance(name, str) else None
