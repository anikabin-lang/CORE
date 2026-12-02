"""Create an organisation and invite its first org_admin.

There is no self-service sign-up for the pilot: an operator runs this::

    uv run python -m app.admin.create_organization \\
        --name "Demo Recovery Facility" --slug demo-facility --kind recovery_facility \\
        --admin-email admin@example.com --admin-name "Site Admin"

It connects as ``core_app`` (never a superuser), creates the organisation, an
``org_admin`` membership with status ``invited`` and a single-use invitation,
writes audit events, and prints the acceptance link **to this terminal only**.
The link is a credential until used: hand it to the admin over a trusted
channel. It expires after ``INVITATION_TTL_S`` (7 days by default).
"""

from __future__ import annotations

import argparse
import asyncio
import sys

from sqlalchemy.exc import DBAPIError, IntegrityError

from app.core.config import load_settings
from app.core.db import Database
from app.core.email import DisabledEmailSender
from app.core.security import InvalidEmailError, PasswordHashing
from app.modules.identity.service import IdentityService

KINDS = ("recovery_facility", "contractor", "developer", "other")


async def _run(args: argparse.Namespace) -> int:
    settings = load_settings()
    if settings.database is None:
        print("create_organization failed: the database is not configured", file=sys.stderr)
        return 1
    db = Database.from_settings(settings, application_name="core-admin")
    try:
        problems = await db.role_problems()
        if problems:
            print(
                "create_organization failed: refusing to run as a role that bypasses RLS "
                f"({', '.join(problems)}); connect as core_app",
                file=sys.stderr,
            )
            return 1
        service = IdentityService(
            db, settings, PasswordHashing.from_settings(settings), DisabledEmailSender()
        )
        org_id, invitation, token = await service.create_organization(
            name=args.name,
            slug=args.slug,
            kind=args.kind,
            admin_email=args.admin_email,
            admin_display_name=args.admin_name,
        )
    except InvalidEmailError:
        print("create_organization failed: invalid admin email address", file=sys.stderr)
        return 1
    except IntegrityError:
        print(
            "create_organization failed: the slug is taken or a value is invalid", file=sys.stderr
        )
        return 1
    except (OSError, DBAPIError) as exc:
        print(f"create_organization failed: {type(exc).__name__}", file=sys.stderr)
        return 1
    finally:
        await db.dispose()

    print(f"organization {org_id} created ({args.slug})")
    print(f"invited org_admin: {invitation.email} (expires {invitation.expires_at.isoformat()})")
    print("acceptance link (single use; share only with the admin):")
    print(f"  {service.invitation_link(token)}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.admin.create_organization")
    parser.add_argument("--name", required=True)
    parser.add_argument("--slug", required=True, help="lower-case letters, digits and hyphens")
    parser.add_argument("--kind", required=True, choices=KINDS)
    parser.add_argument("--admin-email", required=True)
    parser.add_argument("--admin-name", default=None)
    return asyncio.run(_run(parser.parse_args(argv)))


if __name__ == "__main__":
    raise SystemExit(main())
