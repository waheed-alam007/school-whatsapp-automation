from __future__ import annotations

import argparse
import sys
import uuid

from app.core.db import SessionLocal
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
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
