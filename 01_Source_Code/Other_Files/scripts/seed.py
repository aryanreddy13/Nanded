"""Seed the database from a domain's CSVs. Usage: python scripts/seed.py --domain district [--reset]"""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from sqlmodel import Session, SQLModel  # noqa: E402

from app.config import get_settings  # noqa: E402
from app.db.seed import seed_domain  # noqa: E402
from app.db.session import get_engine, init_db  # noqa: E402
from app.domain.loader import load_domain  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--domain", default="district")
    ap.add_argument("--reset", action="store_true", help="drop and recreate all tables first")
    args = ap.parse_args()
    engine = get_engine(get_settings())
    if args.reset:
        from app.db import models  # noqa: F401

        SQLModel.metadata.drop_all(engine)
    init_db(engine)
    with Session(engine) as s:
        r = seed_domain(s, load_domain(args.domain, ROOT))
    print(f"categories={r.categories} departments={r.departments} history={r.history} officers={r.officers}")
    for a in r.anomalies:
        print("ANOMALY", a)


if __name__ == "__main__":
    main()
