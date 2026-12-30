"""Set the login passwords of the departments and the supervisor. Run from backend/:

    python -m app.set_password --account D002 [--domain district]   # what is typed at the login, or SUPERVISOR
    python -m app.set_password --all          # one shared password for every account of both domains (demos only)
    python -m app.set_password --missing      # only accounts without a password; the others keep theirs

Departments that a policy update adds later get their password here too, from the applied policy or the folder of updates.

The password is read from the OFFICER_PASSWORD environment variable, or asked for."""
import argparse
import csv
import getpass
import io
import json
import os
import re
import sys

from sqlmodel import Session, select

from app.auth import set_password
from app.config import Settings, get_settings
from app.db.models import OfficerCredential, PolicyVersion
from app.db.session import get_engine, init_db
from app.domain.loader import load_domain
from app.rules.bundle import DEPARTMENTS


def _accounts(domain, session: Session, settings: Settings) -> list[str]:
    """The logins of the domain, of every applied policy, and of the updates that wait in the folder."""
    ids = list(domain.officers)
    tables = [json.loads(v.files_json or "{}").get(DEPARTMENTS, "") for v in session.exec(select(PolicyVersion).where(PolicyVersion.domain == domain.name))]
    if domain.name == settings.domain:
        tables += [p.read_text(encoding="utf-8-sig", errors="replace") for p in sorted((settings.repo_root / "new files").glob(f"*/{DEPARTMENTS}"))]
    for text in tables:
        ids += [i for row in csv.DictReader(io.StringIO(text)) if re.fullmatch(r"[A-Z]+\d+", i := (row.get("department_id") or "").strip())]
    return list(dict.fromkeys(ids))


def main(argv: list[str] | None = None, settings: Settings | None = None) -> int:
    ap = argparse.ArgumentParser(prog="app.set_password", description="Set login passwords")
    who = ap.add_mutually_exclusive_group(required=True)
    who.add_argument("--account", "--officer", dest="account", help="the login ID, such as D002, or SUPERVISOR")
    who.add_argument("--all", action="store_true", help="every account of both domains (demos only)")
    who.add_argument("--missing", action="store_true", help="accounts of both domains without a password")
    ap.add_argument("--domain", help="default: the configured domain")
    args = ap.parse_args(argv)
    settings = settings or get_settings()
    names = ["district", "college"] if (args.all or args.missing) and not args.domain else [args.domain or settings.domain]
    engine = get_engine(settings)
    init_db(engine)
    domains = {name: load_domain(name, settings.repo_root) for name in names}
    with Session(engine) as s:
        targets = [(name, oid) for name in names for oid in _accounts(domains[name], s, settings)
                   if args.all or args.missing or args.account == "SUPERVISOR" == oid or args.account == domains[name].accounts.login_id(oid, domains[name].departments)]
    if not targets:
        print(f"no account {args.account} in {names[0]}", file=sys.stderr)
        return 1
    if args.missing:
        with Session(engine) as s:
            targets = [t for t in targets if s.get(OfficerCredential, t) is None]
        if not targets:
            print("every account has a password")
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
    print(f"password set for {len(targets)} account(s); type at the login:")
    for name, oid in targets:
        domain = domains[name]
        print(f"  {domain.accounts.login_id(oid, domain.departments):<11} {domain.officers[oid].name if oid in domain.officers else 'a department of a policy update'} ({name})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
