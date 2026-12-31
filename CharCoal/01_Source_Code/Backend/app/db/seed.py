"""Seed the database from a validated domain. Idempotent; history is replaced wholesale so rows
removed from the CSV disappear (evaluation swaps in unseen data)."""
import hashlib
from dataclasses import dataclass, field
from datetime import date

from sqlalchemy import Engine
from sqlmodel import Session, delete

from app.db.models import HistoricalCase, SeedCategory, SeedDepartment, SeedMeta, SeedOfficer
from app.db.session import begin_alone
from app.domain.loader import HISTORY_COLUMNS, DomainConfigError, int_cell, parse_bool, read_csv, required_cell
from app.domain.models import DomainConfig


@dataclass
class SeedReport:
    categories: int = 0
    departments: int = 0
    history: int = 0
    officers: int = 0
    anomalies: list[str] = field(default_factory=list)


def _date(raw: str, path, line: int, fld: str) -> date | None:
    raw = (raw or "").strip()
    if not raw:
        return None
    try:
        return date.fromisoformat(raw)
    except ValueError as e:
        raise DomainConfigError(path, line, fld, f"bad date {raw!r}") from e


def load_history(domain: DomainConfig) -> tuple[list[HistoricalCase], list[str]]:
    path = domain.history_path
    cases, anomalies = [], []
    for line, row in read_csv(path, HISTORY_COLUMNS):
        cat_id = required_cell(row, "category_id", path, line)
        if cat_id not in domain.categories:
            raise DomainConfigError(path, line, "category_id", f"unknown category {cat_id}")
        dep_id = required_cell(row, "department_id", path, line)
        if dep_id not in domain.departments:
            raise DomainConfigError(path, line, "department_id", f"unknown department {dep_id}")
        b = lambda f: parse_bool(row.get(f, ""), path=path, row=line, field=f)  # noqa: E731
        case = HistoricalCase(
            grievance_id=required_cell(row, "grievance_id", path, line),
            complaint_text=row["complaint_text"],
            category_id=cat_id,
            category=row["category"],
            subcategory=row["subcategory"],
            department_id=dep_id,
            broad_location_taluka=required_cell(row, "broad_location_taluka", path, line),
            broad_location_locality=required_cell(row, "broad_location_locality", path, line),
            submission_date=_date(required_cell(row, "submission_date", path, line), path, line, "submission_date"),
            resolution_date=_date(row.get("resolution_date", ""), path, line, "resolution_date"),
            status=required_cell(row, "status", path, line),
            resolution_text=row.get("resolution_text", ""),
            citizen_feedback=row.get("citizen_feedback", ""),
            priority=required_cell(row, "priority", path, line),
            sla_days=int_cell(row, "sla_days", path, line),
            sensitive=b("sensitive"),
            identity_hiding=b("identity_hiding"),
            resolution_actor=row.get("resolution_actor", "").strip(),
            ai_auto_closed=b("ai_auto_closed"),
            data_origin=row.get("data_origin", ""),
        )
        # The history row's own flag may disagree with the master; the master is the policy source.
        if domain.categories[cat_id].sensitive and case.ai_auto_closed:
            anomalies.append(f"{case.grievance_id}: sensitive case marked ai_auto_closed (RULE-1 violation in source data)")
        cases.append(case)
    return cases, anomalies


def history_fingerprint(domain: DomainConfig) -> str:
    return hashlib.sha256(domain.history_path.read_bytes()).hexdigest()


def needs_reseed(session: Session, domain: DomainConfig) -> bool:
    meta = session.get(SeedMeta, domain.name)
    return meta is None or meta.history_sha256 != history_fingerprint(domain)


def seed_domain(session: Session, domain: DomainConfig) -> SeedReport:
    report = SeedReport()
    for c in domain.categories.values():
        session.merge(SeedCategory(
            category_id=c.category_id, category=c.category, subcategory=c.subcategory,
            responsible_department_id=c.responsible_department_id, sla_days=c.sla_days,
            sensitive=c.sensitive, identity_hiding=c.identity_hiding,
            default_priority=c.default_priority.value, auto_resolution_allowed=c.auto_resolution_allowed,
        ))
    for d in domain.departments.values():
        session.merge(SeedDepartment(department_id=d.department_id, department_name=d.department_name))
    session.exec(delete(SeedOfficer))  # only the logins there are now
    for o in domain.officers.values():
        session.merge(SeedOfficer(officer_id=o.officer_id, department_id=o.department_id, level=o.level, max_load=o.max_load))
    cases, report.anomalies = load_history(domain)  # validate fully before touching stored history
    session.exec(delete(HistoricalCase))
    session.add_all(cases)
    session.merge(SeedMeta(domain=domain.name, history_sha256=history_fingerprint(domain)))
    session.commit()
    report.categories, report.departments = len(domain.categories), len(domain.departments)
    report.officers, report.history = len(domain.officers), len(cases)
    return report


def seed_if_needed(engine: Engine, domain: DomainConfig, force: bool = False) -> bool:
    """At startup. One server at a time: another that starts at the same moment waits, and finds it done."""
    with Session(engine) as session:
        if engine.dialect.name == "sqlite":
            begin_alone(session.connection())  # look and fill as one step
        if not (force or needs_reseed(session, domain)):
            return False
        seed_domain(session, domain)
        return True
