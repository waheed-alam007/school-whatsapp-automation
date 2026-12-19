from __future__ import annotations

import argparse
import sys
import uuid

from app.core.db import SessionLocal
from app.modules.auth.bootstrap import bootstrap_first_school
from app.modules.messaging.seed import seed_approved_templates


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="schoolsystem")
    subparsers = parser.add_subparsers(dest="command", required=True)

    seed = subparsers.add_parser(
        "seed-templates",
        help="Insert approved WhatsApp message templates for a school.",
    )
    seed.add_argument("--school-id", type=uuid.UUID)
    seed.add_argument("--school-slug")

    bootstrap = subparsers.add_parser(
        "bootstrap",
        help="Create the first school and its admin against an empty database.",
    )
    bootstrap.add_argument("--school-name", required=True)
    bootstrap.add_argument("--slug", required=True)
    bootstrap.add_argument("--timezone", required=True)
    bootstrap.add_argument("--admin-email", required=True)
    bootstrap.add_argument("--admin-password", required=True)
    bootstrap.add_argument("--admin-name", required=True)

    args = parser.parse_args(argv)
    if args.command == "seed-templates":
        if args.school_id is None and not args.school_slug:
            parser.error("seed-templates requires --school-id or --school-slug")
        session = SessionLocal()
        try:
            rows = seed_approved_templates(
                session, school_id=args.school_id, school_slug=args.school_slug
            )
        except ValueError as exc:
            print(str(exc), file=sys.stderr)
            return 1
        finally:
            session.close()
        print(f"seeded {len(rows)} approved templates")
        return 0
    if args.command == "bootstrap":
        session = SessionLocal()
        try:
            school, admin = bootstrap_first_school(
                session,
                school_name=args.school_name,
                slug=args.slug,
                timezone=args.timezone,
                admin_email=args.admin_email,
                admin_password=args.admin_password,
                admin_name=args.admin_name,
            )
        except ValueError as exc:
            print(str(exc), file=sys.stderr)
            return 1
        finally:
            session.close()
        print(f"created school {school.slug} and admin {admin.email}")
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
