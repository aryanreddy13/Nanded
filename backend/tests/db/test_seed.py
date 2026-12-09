import csv
import shutil
from pathlib import Path

import pytest
from sqlmodel import Session, SQLModel, create_engine, func, select

from app.db.models import GrievanceStatus, HistoricalCase
from app.db.seed import seed_domain
from app.domain.loader import load_domain

ROOT = Path(__file__).resolve().parents[3]


@pytest.fixture
def session():
    engine = create_engine("sqlite://")
    SQLModel.metadata.create_all(engine)
    with Session(engine) as s:
        yield s


def test_seed_counts(session):
    report = seed_domain(session, load_domain("district", ROOT))
    assert (report.categories, report.departments, report.history) == (30, 20, 800)
    assert report.officers >= 60
    assert session.exec(select(func.count()).select_from(HistoricalCase)).one() == 800


def test_seed_idempotent(session):
    d = load_domain("district", ROOT)
    seed_domain(session, d)
    report = seed_domain(session, d)
    assert report.history == 800
    assert session.exec(select(func.count()).select_from(HistoricalCase)).one() == 800


def test_seed_reports_sensitive_autoclose_anomaly(tmp_path, session):
    shutil.copytree(ROOT / "config", tmp_path / "config")
    shutil.copytree(ROOT / "data/district", tmp_path / "data/district")
    path = tmp_path / "data/district/mock_grievance_history.csv"
    with path.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    idx = next(i for i, r in enumerate(rows) if r["sensitive"] == "True")
    rows[idx]["ai_auto_closed"] = "True"
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    report = seed_domain(session, load_domain("district", tmp_path))
    assert any(rows[idx]["grievance_id"] in a for a in report.anomalies)


def test_history_unknown_category_refuses(tmp_path, session):
    shutil.copytree(ROOT / "config", tmp_path / "config")
    shutil.copytree(ROOT / "data/district", tmp_path / "data/district")
    path = tmp_path / "data/district/mock_grievance_history.csv"
    with path.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    rows[0]["category_id"] = "C999"
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    from app.domain.loader import DomainConfigError

    with pytest.raises(DomainConfigError, match="C999"):
        seed_domain(session, load_domain("district", tmp_path))


def test_no_rejected_status():
    assert "REJECTED" not in GrievanceStatus.__members__


def test_reseed_replaces_history_when_csv_changes(tmp_path, session):
    from app.db.seed import needs_reseed

    shutil.copytree(ROOT / "config", tmp_path / "config")
    shutil.copytree(ROOT / "data/district", tmp_path / "data/district")
    d = load_domain("district", tmp_path)
    seed_domain(session, d)
    assert not needs_reseed(session, d)
    path = tmp_path / "data/district/mock_grievance_history.csv"
    lines = path.read_text(encoding="utf-8-sig").splitlines(keepends=True)
    path.write_text("".join(lines[:-10]), encoding="utf-8")  # unseen data: 10 fewer rows
    assert needs_reseed(session, d)
    report = seed_domain(session, d)
    assert report.history == 790
    assert session.exec(select(func.count()).select_from(HistoricalCase)).one() == 790
