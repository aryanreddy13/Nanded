"""One login per department instead of single officers: brings an existing database along when the server starts.

Cases, tasks, instructions and open questions that name an officer ("D004-O1") name the department ("D004") afterwards.
Where somebody acted as supervisor it is SUPERVISOR. What was written as history (audit log, status history, escalation
events, closure reports, decided questions) keeps the old names. Safe to run again: it only finds what is still old."""
import json
import logging
import re
import shutil
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import Engine
from sqlmodel import Session, select

from app.db.models import (CaseStanding, DepartmentTask, Grievance, GrievanceStatus as S, ReviewItem, SeedOfficer,
                           VerificationCycle, WorkOrder)
from app.db.session import begin_alone
from app.domain.models import DomainConfig

log = logging.getLogger("nyaya.migration")
OLD = re.compile(r"^([A-Z]+\d+)-[A-Z]+\d+$")  # D004-O1, D004-S1, D004-R1
WAITING = ("open", "info_requested")


def account_of(old: str | None) -> str | None:
    """The department an old officer ID belongs to; anything else stays what it is."""
    m = OLD.match(old or "")
    return m.group(1) if m else old


def _is_old(x: str | None) -> bool:
    return bool(OLD.match(x or ""))


def needed(session: Session) -> bool:
    for col in (Grievance.officer_id, DepartmentTask.officer_id, DepartmentTask.escalated_to, WorkOrder.officer_id, CaseStanding.owner_id, VerificationCycle.officer_id, SeedOfficer.officer_id):
        if any(map(_is_old, session.exec(select(col).where(col.like("%-%")).distinct()))):
            return True
    return session.exec(select(ReviewItem.id).where(ReviewItem.kind.in_(("supervisor", "low_confidence", "sensitive", "reassign")), ReviewItem.state.in_(WAITING))).first() is not None


def backup(engine: Engine) -> Path | None:
    """A copy beside the database, made once before the first change."""
    name = engine.url.database
    if engine.dialect.name != "sqlite" or not name or name == ":memory:":
        return None
    src = Path(name)
    dst = src.with_name(f"{src.stem}.before-departments{src.suffix}")
    if dst.exists():
        return dst
    part = dst.with_name(dst.name + ".part")
    a, b = sqlite3.connect(src), sqlite3.connect(part)
    try:
        a.backup(b)  # with what is still in the write-ahead log
    finally:
        a.close()
        b.close()
    shutil.move(part, dst)
    return dst


def migrate(engine: Engine, domain: DomainConfig, now: datetime | None = None) -> dict:
    """All of it or nothing. Returns how many rows of each kind changed."""
    now, boss = now or datetime.now(timezone.utc), domain.accounts.supervisor_id
    with Session(engine) as session:
        if not needed(session):
            return {}
    n: dict[str, int] = {}
    with Session(engine) as session:
        if engine.dialect.name == "sqlite":
            begin_alone(session.connection())
        if not needed(session):  # another server that started at the same moment has done it
            return {}
        copy = backup(engine)  # nobody can write now

        def count(what: str, row) -> None:
            n[what] = n.get(what, 0) + 1
            session.add(row)

        cases = {g.id: g for g in session.exec(select(Grievance))}
        for g in cases.values():
            if g.officer_id is None:
                continue
            if _is_old(g.officer_id) or g.assigned_at is None:
                g.officer_id = account_of(g.officer_id) if g.department_id is None else g.department_id
                g.assigned_at = g.assigned_at or now  # the time to accept starts today
                if g.status != S.ASSIGNED:
                    g.accepted_at = g.accepted_at or now
                g.escalation_level = min(g.escalation_level or 1, 2)
                count("cases", g)
        for t in session.exec(select(DepartmentTask)):
            if _is_old(t.officer_id) or _is_old(t.escalated_to):
                t.officer_id = boss if t.kind is not None else t.department_id
                if t.escalated_to:
                    t.escalated_to = boss
                count("tasks", t)
        for w in session.exec(select(WorkOrder)):
            if _is_old(w.officer_id):
                w.officer_id = account_of(w.officer_id)
                count("work_orders", w)
        for st in session.exec(select(CaseStanding)):
            if _is_old(st.owner_id):
                st.level = min(st.level, 2)
                st.owner_id = boss if st.level >= 2 else account_of(st.owner_id)
                count("standings", st)
        for c in session.exec(select(VerificationCycle)):
            if _is_old(c.officer_id):
                c.officer_id = account_of(c.officer_id)
                count("reports_open", c)
        for i in session.exec(select(ReviewItem).where(ReviewItem.state.in_(WAITING))):
            g, said = cases.get(i.grievance_id), json.loads(i.payload_json or "{}")
            if i.kind == "reassign" or (i.kind in ("supervisor", "low_confidence", "sensitive") and (g is None or g.officer_id is not None)):
                i.state = "superseded"  # it asked for another officer, or for one at all
                count("questions_settled", i)
                continue
            was = i.kind
            if i.kind in ("supervisor", "low_confidence", "sensitive"):
                i.kind = "unidentified"
            mapped = _mapped(said, boss)
            if was != i.kind or mapped != said:
                i.payload_json = json.dumps(mapped)
                count("questions", i)
        for o in session.exec(select(SeedOfficer)):
            if _is_old(o.officer_id):
                n["old_logins"] = n.get("old_logins", 0) + 1
                session.delete(o)
        session.commit()
    log.info("one login per department: %s changed; the database before it is %s", n, copy)
    return n


def _mapped(x, boss: str):
    if isinstance(x, dict):
        return {k: _mapped(v, boss) for k, v in x.items() if k != "eligible_officers"}
    if isinstance(x, list):
        return [_mapped(v, boss) for v in x]
    if isinstance(x, str) and _is_old(x):
        return boss if re.search(r"-S\d+$", x) else account_of(x)
    return x
