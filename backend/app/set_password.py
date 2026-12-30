"""Set officer login passwords. Run from backend/:

    python -m app.set_password --officer D001-O1 [--domain district]
    python -m app.set_password --all          # one shared password for every officer of both domains (demos only)
    python -m app.set_password --missing      # only officers who have no password yet; the others keep theirs

The password is read from the OFFICER_PASSWORD environment variable, or asked for."""
import argparse
import getpass
import os
import sys

from sqlmodel import Session

from app.auth import set_password
from app.config import Settings, get_settings
from app.db.models import OfficerCredential
from app.db.session import get_engine, init_db
from app.domain.loader import load_domain


def _staff(domain) -> list[str]:
    return [*domain.officers, *domain.reserve_officers]


def main(argv: list[str] | None = None, settings: Settings | None = None) -> int:
    ap = argparse.ArgumentParser(prog="app.set_password", description="Set officer login passwords")
    who = ap.add_mutually_exclusive_group(required=True)
    who.add_argument("--officer")
    who.add_argument("--all", action="store_true", help="every officer of both domains (demos only)")
    who.add_argument("--missing", action="store_true", help="officers of both domains who have no password yet")
    ap.add_argument("--domain", help="default: the configured domain")
    args = ap.parse_args(argv)
    settings = settings or get_settings()
    names = ["district", "college"] if (args.all or args.missing) and not args.domain else [args.domain or settings.domain]
    targets = [(name, oid) for name in names for oid in _staff(load_domain(name, settings.repo_root))
               if args.all or args.missing or oid == args.officer]
    if not targets:
        print(f"no officer {args.officer} in {names[0]}", file=sys.stderr)
        return 1
    engine = get_engine(settings)
    init_db(engine)
    if args.missing:
        with Session(engine) as s:
            targets = [t for t in targets if s.get(OfficerCredential, t) is None]
        if not targets:
            print("every officer has a password")
            return 0
    password = os.environ.get("OFFICER_PASSWORD") or getpass.getpass("New password: ")
    with Session(engine) as s:
        try:
            for name, oid in targets:
                set_password(s, name, oid, password)
        except ValueError as e:
            print(e, file=sys.stderr)
            return 1
        s.commit()
    engine.dispose()
    print(f"password set for {len(targets)} officer(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
