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
    assert report.officers == 21  # 20 departments and the supervisor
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


def _rewrite(path, mutate):
    with path.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    fields = list(rows[0])
    rows, fields = mutate(rows, fields)
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def _domain_copy(tmp_path):
    shutil.copytree(ROOT / "config", tmp_path / "config")
    shutil.copytree(ROOT / "data/district", tmp_path / "data/district")
    return tmp_path


def test_history_blank_sla_names_file_row_column(tmp_path, session):
    from app.domain.loader import DomainConfigError

    root = _domain_copy(tmp_path)
    def blank(rows, fields):
        rows[2]["sla_days"] = ""
        return rows, fields
    _rewrite(root / "data/district/mock_grievance_history.csv", blank)
    with pytest.raises(DomainConfigError) as e:
        seed_domain(session, load_domain("district", root))
    msg = str(e.value)
    assert "mock_grievance_history.csv" in msg and "row 4" in msg and "column 'sla_days'" in msg


def test_history_missing_column_named(tmp_path, session):
    from app.domain.loader import DomainConfigError

    root = _domain_copy(tmp_path)
    _rewrite(root / "data/district/mock_grievance_history.csv",
             lambda rows, fields: (rows, [f for f in fields if f != "submission_date"]))
    with pytest.raises(DomainConfigError, match="column 'submission_date'"):
        seed_domain(session, load_domain("district", root))


def test_history_bad_date_named(tmp_path, session):
    from app.domain.loader import DomainConfigError

    root = _domain_copy(tmp_path)
    def bad(rows, fields):
        rows[0]["submission_date"] = "31/02/2025"
        return rows, fields
    _rewrite(root / "data/district/mock_grievance_history.csv", bad)
    with pytest.raises(DomainConfigError, match="row 2 column 'submission_date'"):
        seed_domain(session, load_domain("district", root))


def test_servers_that_start_together_on_an_empty_database_fill_it_once(tmp_path):
    """Both saw "nothing there yet" and inserted the same rows: the second one did not start."""
    import threading

    from app.config import Settings
    from app.db.seed import seed_if_needed
    from app.db.session import get_engine, init_db

    domain, gate, filled, failed = load_domain("district", ROOT), threading.Barrier(4), [], []
    engines = [get_engine(Settings(_env_file=None, database_url=f"sqlite:///{(tmp_path / 'x.db').as_posix()}")) for _ in range(4)]
    init_db(engines[0])

    def start(engine):
        gate.wait()
        try:
            filled.append(seed_if_needed(engine, domain))
        except Exception as e:  # noqa: BLE001
            failed.append(repr(e)[:200])

    ts = [threading.Thread(target=start, args=(e,)) for e in engines]
    [t.start() for t in ts]
    [t.join(60) for t in ts]
    [e.dispose() for e in engines]
    assert not failed
    assert sorted(filled) == [False, False, False, True]
