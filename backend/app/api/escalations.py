"""Extension 07 for officers: which cases are urgent, overdue, disputed or handed up, why, and how that develops."""
from collections import defaultdict
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlmodel import Session, func, select

from app.api.deps import get_domain, get_session, require_supervisor
from app.api.grievances import _load, _now
from app.core import escalation, priority, rework
from app.core.dates import aware, ist
from app.db.models import CaseStanding, EscalationEvent, Grievance, GrievanceStatus, PriorityEntry
from app.domain.models import DomainConfig
from app.ledger import chain
from app.privacy.redact import redact

router = APIRouter(prefix="/api", tags=["escalation"], dependencies=[Depends(require_supervisor)])  # ordinary officers do their work, supervisors steer
BUCKETS = ("critical", "high", "overdue", "disputed", "escalated", "human")


def _visible(domain: DomainConfig):
    return select(Grievance).where(Grievance.domain == domain.name)


def _case(session: Session, domain: DomainConfig, gid: str) -> Grievance:
    g = _load(session, gid)
    if g.domain != domain.name:
        raise HTTPException(403, "this case belongs to another domain")
    return g


@router.get("/escalations")
def escalations(request: Request, bucket: str | None = Query(default=None, pattern=f"^({'|'.join(BUCKETS)})$"), department: str | None = None, taluka: str | None = None,
                severity: str | None = None, level: int | None = None, officer: str | None = None, prio: str | None = Query(default=None, alias="priority"),
                session: Session = Depends(get_session), domain: DomainConfig = Depends(get_domain)) -> dict:
    now = _now(request)
    everyone = session.exec(_visible(domain).where(Grievance.status != GrievanceStatus.CLOSED)).all()
    ids = [g.id for g in everyone]
    standing = {s.grievance_id: s for s in session.exec(select(CaseStanding).where(CaseStanding.grievance_id.in_(ids)))}
    events: dict[str, list[EscalationEvent]] = defaultdict(list)
    for e in session.exec(select(EscalationEvent).where(EscalationEvent.grievance_id.in_(ids)).order_by(EscalationEvent.id)):
        events[e.grievance_id].append(e)
    newest = select(func.max(PriorityEntry.id)).where(PriorityEntry.grievance_id.in_(ids)).group_by(PriorityEntry.grievance_id)
    scores = {p.grievance_id: p for p in session.exec(select(PriorityEntry).where(PriorityEntry.id.in_(newest)))}
    rounds = rework.latest(session, [g.id for g in everyone if g.rework_due_at])

    rows, options = [], {"departments": {}, "talukas": set(), "officers": {}}
    for g in everyone:
        cat, st, mine, p = domain.rule(g.category_id, g.taluka), standing.get(g.id), events[g.id], scores.get(g.id)
        owner, dep = domain.officers.get(g.officer_id or ""), domain.departments.get(g.department_id or "")
        runs = g.status not in priority.DONE
        due = st.due_at if st and st.due_at else None if st and st.human_at else g.rework_due_at or g.due_at
        kind = None if due is None else "escalation" if st and st.due_at else "rework" if g.rework_due_at else "original"
        lvl = st.level if st else owner.level if owner else 1
        row = {
            "grievance_id": g.id, "status": g.status, "category_name": f"{cat.category} / {cat.subcategory}" if cat else None, "department_id": g.department_id,
            "department_name": dep.department_name if dep else None, "taluka": g.taluka, "severity": cat.default_priority.value if cat else None, "priority": g.priority,
            "score": g.adaptive_score, "previous_score": p.previous_score if p else None, "components": escalation.score_view(p)["components"] if p else None,
            "officer_id": g.officer_id, "officer_name": owner.name if owner else None, "level": lvl, "level_name": escalation.role_of(domain, lvl),
            "human_since": st.human_at if st else None, "disputes": sum(e.trigger == "dispute" for e in mine), "violations": sum(map(priority.is_violation, mine)),
            "escalations": sum(e.outcome == "moved" for e in mine), "round": r.round if (r := rounds.get(g.id)) else 0, "due_at": due, "due_kind": kind,
            "original_due_at": g.due_at, "overdue": runs and (min(aware(d) for d in (due, g.due_at) if d) < now), "submitted_at": g.submitted_at, "waiting_for_citizen": not runs}
        options["talukas"].add(g.taluka)
        if g.department_id:
            options["departments"][g.department_id] = row["department_name"]
        if g.officer_id:
            options["officers"][g.officer_id] = row["officer_name"]
        if all(want is None or row[k] == want for k, want in (("department_id", department), ("taluka", taluka), ("severity", severity), ("priority", prio),
                                                              ("officer_id", officer), ("level", level))):
            rows.append(row)
    fits = {"critical": lambda r: r["priority"] == "CRITICAL", "high": lambda r: r["priority"] == "HIGH", "overdue": lambda r: r["overdue"],
            "disputed": lambda r: r["disputes"] > 0, "escalated": lambda r: r["escalations"] > 0, "human": lambda r: r["human_since"] is not None}
    shown = [r for r in rows if bucket is None or fits[bucket](r)]
    shown.sort(key=lambda r: (r["human_since"] is None, -priority.NAMES.index(r["priority"]), -(r["score"] or 0), r["grievance_id"]))
    return {"now": now, "counts": {k: sum(map(f, rows)) for k, f in fits.items()}, "total": len(rows), "cases": shown[:300],
            "weights": domain.adaptive_priority.weights.model_dump(), "limits": domain.adaptive_priority.levels,
            "levels": [{"level": e.level, "name": e.role} for e in domain.escalation_chain], "authority": domain.escalation.authority, "label": "recommendation",
            "options": {"departments": [{"id": k, "name": v} for k, v in sorted(options["departments"].items())], "talukas": sorted(options["talukas"]),
                        "officers": [{"id": k, "name": v} for k, v in sorted(options["officers"].items())]}}


@router.get("/escalations/trends")
def trends(request: Request, days: int = Query(default=30, ge=7, le=180), session: Session = Depends(get_session),
           domain: DomainConfig = Depends(get_domain)) -> dict:
    """Per day (in India): the average score of the cases open at its end, and the deadlines found missed on it."""
    now = _now(request)
    cases = session.exec(_visible(domain)).all()
    ids, closed = [g.id for g in cases], {g.id: aware(g.closed_at) for g in cases if g.status == GrievanceStatus.CLOSED and g.closed_at}
    entries = session.exec(select(PriorityEntry.grievance_id, PriorityEntry.score, PriorityEntry.at).where(PriorityEntry.grievance_id.in_(ids)).order_by(PriorityEntry.id)).all()
    missed: dict = defaultdict(int)
    for at in session.exec(select(EscalationEvent.at).where(EscalationEvent.grievance_id.in_(ids), EscalationEvent.trigger.endswith("_sla"))):
        missed[ist(at).date()] += 1
    today, out, i, latest = ist(now).date(), [], 0, {}
    for n in range(days - 1, -1, -1):
        d = today - timedelta(days=n)
        while i < len(entries) and ist(entries[i][2]).date() <= d:
            latest[entries[i][0]] = entries[i][1]
            i += 1
        there = [v for gid, v in latest.items() if gid not in closed or ist(closed[gid]).date() > d]
        out.append({"day": d.isoformat(), "average_score": round(sum(there) / len(there), 2) if there else None, "cases": len(there), "breaches": missed[d]})
    return {"days": out, "label": "recommendation"}


@router.get("/grievances/{gid}/escalation")
def of_case(gid: str, request: Request, session: Session = Depends(get_session), domain: DomainConfig = Depends(get_domain)) -> dict:
    return escalation.detail(session, domain, _case(session, domain, gid), _now(request))


class LowerIn(BaseModel):
    points: float = Field(gt=0, le=100)
    reason: str = Field(min_length=10, max_length=500)
    evidence: str = Field(min_length=3, max_length=300)  # what shows it: a report, an inspection, a letter


@router.post("/grievances/{gid}/priority")
def lower(gid: str, body: LowerIn, request: Request, user: str = Depends(require_supervisor),
          session: Session = Depends(get_session), domain: DomainConfig = Depends(get_domain)) -> dict:
    """The only way down: a supervisor, with a reason and the evidence. Never below the category's own level, and not while
    a case waits for human intervention."""
    _case(session, domain, gid)
    now: datetime = _now(request)

    def work(record) -> None:
        g = session.get(Grievance, gid)
        if g.status == GrievanceStatus.CLOSED:
            raise HTTPException(409, "the case is closed")
        st = session.get(CaseStanding, gid)
        if st and st.human_at:
            raise HTTPException(409, "human intervention is required; the score cannot take that away")
        if priority.last_entry(session, gid) is None:
            priority.recalculate(session, domain, g, now, "first", "first calculation", record)
        priority.recalculate(session, domain, g, now, "adjusted", redact(f"{body.reason.strip()} (evidence: {body.evidence.strip()})").text, record, off=body.points, user=user)

    chain.in_one(session, work)
    return escalation.score_view(priority.last_entry(session, gid))
