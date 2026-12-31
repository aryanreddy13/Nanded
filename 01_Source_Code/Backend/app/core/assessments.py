"""Several departments look at one complaint at the same time and say whether it is theirs. Each has a row of its own, so
nobody overwrites another. Their answers give a recommendation (RULE-7): one accountable department, others with a part of
the work. Answering makes nobody the owner; the supervisor decides (app/core/handover.py place)."""
import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from sqlmodel import Session, select

from app.agents.logging import log_ai
from app.core.dates import aware
from app.core.handover import MOVABLE, HandoverError, _change, _name, confidential
from app.core.lifecycle import works_of
from app.db.models import Alert, DepartmentAssessment as Row, Grievance, StatusEvent
from app.domain.models import DomainConfig, Officer
from app.ledger import chain
from app.ledger.records import HumanRecord
from app.notify.channels import Notifier, OutgoingMessage
from app.privacy.redact import redact

VERDICTS = ("owner", "part", "not_ours")


def of_case(session: Session, gid: str) -> list[Row]:
    return list(session.exec(select(Row).where(Row.grievance_id == gid).order_by(Row.id)))


def _record(record, g: Grievance, user: str, decision: str, note: str) -> None:
    record(HumanRecord(actor="HUMAN", user_id=user, timestamp=datetime.now(timezone.utc), tool="assessment", record_id=g.id, decision=decision, note=note))


def _mail(session: Session, g: Grievance, to: str, template: str, body: str) -> None:
    Notifier.mock(session).send(OutgoingMessage(channel="email", recipient_ref=to, template=template, body=body, grievance_id=g.id, tier=(g.priority or "LOW").title()))


def ask(session: Session, domain: DomainConfig, gid: str, me: Officer, departments: list[str], question: str, now: datetime) -> None:
    question = redact(question.strip()).text

    def work(g: Grievance, record) -> None:
        if me.level < 2:
            raise HandoverError(403, "the supervisor asks the departments")
        if g.status not in MOVABLE:
            raise HandoverError(409, f"this case is {g.status}")
        if confidential(g) and g.category_id is not None:  # one without a category is only protected until somebody has read it
            raise HandoverError(409, "a confidential case is not shown to other departments", "RULE-1")
        there = {a.department_id for a in of_case(session, gid)}
        for d in dict.fromkeys(departments):
            if d not in domain.departments or d not in domain.officers:
                raise HandoverError(422, f"unknown department {d}")
            if d in there:
                raise HandoverError(409, f"{_name(domain, d)} was asked already")
            session.add(Row(grievance_id=gid, department_id=d, question=question, asked_by=me.officer_id, asked_at=now, due_at=now + timedelta(hours=domain.assignment.assessment_hours)))
            _mail(session, g, f"officer:{d}", "assessment_asked", f"The supervisor asks whether complaint {gid} is yours. Answer within {domain.assignment.assessment_hours} hours under \"Is this ours?\".")
        names = ", ".join(_name(domain, d) for d in dict.fromkeys(departments))
        session.add(StatusEvent(grievance_id=gid, from_status=g.status, to_status=g.status, actor="HUMAN", user_id=me.officer_id, note=f"asked for an assessment: {names}", at=now))
        _record(record, g, me.officer_id, "ASSESSMENT_ASKED", ", ".join(dict.fromkeys(departments)))

    _change(session, gid, work)


def answer(session: Session, domain: DomainConfig, gid: str, me: Officer, verdict: str, finding: str, evidence: str, action: str, after: list[str], now: datetime) -> None:
    clean = {k: redact(v.strip()).text or None for k, v in (("finding", finding), ("evidence", evidence), ("action", action))}

    def work(g: Grievance, record) -> None:
        row = next((a for a in of_case(session, gid) if a.department_id == me.officer_id), None)
        if row is None:
            raise HandoverError(403, "your department was not asked about this complaint")
        if row.closed_at:
            raise HandoverError(409, "the supervisor has decided already")
        if row.answered_at:
            raise HandoverError(409, "your department has answered; the first answer stays")
        if bad := [d for d in after if d not in domain.departments or d == me.officer_id]:
            raise HandoverError(422, f"unknown department {', '.join(bad)}")
        if verdict == "owner" and not works_of(domain, me.officer_id, g.taluka):
            raise HandoverError(422, "your department owns no kind of problem in this place; answer that a part of the work is yours")
        row.verdict, row.finding, row.evidence, row.action = verdict, clean["finding"], clean["evidence"], clean["action"]
        row.after_json, row.answered_by, row.answered_at = json.dumps(after), me.officer_id, now
        session.add(row)
        session.flush()
        _record(record, g, me.officer_id, "ASSESSED", f"{me.officer_id}: {verdict}")
        if all(a.answered_at for a in of_case(session, gid)):
            _mail(session, g, f"officer:{domain.accounts.supervisor_id}", "assessments_ready", f"Every department has answered about complaint {gid}. Please choose the owner.")

    _change(session, gid, work)


def close(session: Session, gid: str, now: datetime) -> list[dict]:
    """The supervisor decided. The answers stay; the departments that were asked no longer see the complaint."""
    rows = of_case(session, gid)
    for a in rows:
        a.closed_at = a.closed_at or now
        session.add(a)
    return [_row(None, a) for a in rows]


def _row(domain: DomainConfig | None, a: Row) -> dict:
    out = {"department_id": a.department_id, "verdict": a.verdict, "finding": a.finding, "evidence": a.evidence, "action": a.action, "after": json.loads(a.after_json)}
    return out if domain is None else {**out, "name": _name(domain, a.department_id), "question": a.question, "asked_at": a.asked_at, "due_at": a.due_at, "answered_at": a.answered_at}


def _circle(needs: dict[str, set[str]]) -> bool:
    from graphlib import CycleError, TopologicalSorter
    try:
        TopologicalSorter(needs).prepare()
        return False
    except CycleError:
        return True


def recommended(domain: DomainConfig, rows: list[Row], guesses: list[dict]) -> dict | None:
    """One owner, at most: of several that claim it, the one the ranking puts first. None before anybody has answered."""
    said = [a for a in rows if a.verdict]
    if not said:
        return None
    score = {x["department_id"]: x["score"] for x in guesses}
    claims = sorted((a.department_id for a in said if a.verdict == "owner"), key=lambda d: (-score.get(d, 0), d))
    primary = claims[0] if claims else None
    others = [a.department_id for a in said if a.verdict == "part"]
    chosen = {d for d in (primary, *others) if d}
    needs = {a.department_id: {d for d in json.loads(a.after_json) if d in chosen} for a in said if a.department_id in chosen}
    why = f"{_name(domain, primary)} says it is theirs" if len(claims) == 1 else \
        f"{len(claims)} departments claim it; {_name(domain, primary)} fits best" if claims else "no department says it is theirs"
    return {"primary": primary, "secondary": others, "after": [] if _circle(needs) else [{"department_id": d, "waits_for": sorted(n)} for d, n in sorted(needs.items()) if n],
            "disagreement": len(claims) != 1 and all(a.answered_at for a in rows), "reason": why, "label": "recommendation"}


def view(session: Session, domain: DomainConfig, g: Grievance) -> dict:
    rows = of_case(session, g.id)
    return {"asked": [_row(domain, a) for a in rows], "recommended": recommended(domain, rows, json.loads(g.ranking_json or "[]"))}


def for_department(session: Session, domain: DomainConfig, me: Officer) -> list[dict]:
    """Only what the department needs to answer: the redacted words, the place and the question. Not the case itself."""
    rows = session.exec(select(Row, Grievance).join(Grievance, Grievance.id == Row.grievance_id).where(
        Row.department_id == me.officer_id, Row.closed_at.is_(None), Grievance.domain == domain.name).order_by(Row.due_at)).all()
    return [{**_row(domain, a), "grievance_id": g.id, "text": g.description_redacted, "english": g.english_text, "taluka": g.taluka, "locality": g.locality,
             "emergency": g.emergency, "submitted_at": g.submitted_at} for a, g in rows if not (confidential(g) and g.category_id is not None)]


def tick(session: Session, domain: DomainConfig, now: datetime) -> int:
    """Departments that contradict each other or do not answer: the supervisor is told once, and the authority once when
    nobody has decided `dispute_hours` later."""
    told, cfg = 0, domain.assignment
    ids = sorted(set(session.exec(select(Row.grievance_id).join(Grievance, Grievance.id == Row.grievance_id).where(Row.closed_at.is_(None), Grievance.domain == domain.name))))
    session.commit()

    def one(gid: str, record) -> int:
        chain.take_database(session)
        g, rows = session.get(Grievance, gid, populate_existing=True), of_case(session, gid)
        for a in rows:
            session.refresh(a)
        if not rows or rows[0].closed_at or g.status not in MOVABLE:
            return 0
        late = [a.department_id for a in rows if not a.answered_at and aware(a.due_at) < now]
        rec = recommended(domain, rows, json.loads(g.ranking_json or "[]"))
        first = rows[0]
        if first.dispute_at is None:
            if not late and not (rec and rec["disagreement"]):
                return 0
            text = f"{gid}: " + (f"no answer from {', '.join(_name(domain, d) for d in late)}" if late else rec["reason"]) + ". Please choose the owner"
            first.dispute_at = now
            session.add_all([first, Alert(kind="assessment_dispute", grievance_id=gid, tier="High", message=text, created_at=now)])
            _mail(session, g, f"officer:{domain.accounts.supervisor_id}", "ownership_dispute", text + ".")
        elif first.authority_at is None and aware(first.dispute_at) + timedelta(hours=cfg.dispute_hours) <= now:
            first.authority_at = now
            who, text = domain.escalation.authority, f"{gid} still has no owner: the departments disagree and nobody has decided for {cfg.dispute_hours} hours"
            session.add_all([first, Alert(kind="ownership_dispute", grievance_id=gid, tier="Critical", message=text, created_at=now)])
            _mail(session, g, f"role:{who}", "ownership_dispute", text + ".")
        else:
            return 0
        log_ai(SimpleNamespace(session=session, now=lambda: now, record=record), tool="assessment", record_id=gid, decision="OWNERSHIP_UNRESOLVED", confidence=1.0,
               summary=text, policy_rule="RULE-8")
        return 1

    for gid in ids:
        told += chain.in_one(session, lambda record, gid=gid: one(gid, record))
    return told
