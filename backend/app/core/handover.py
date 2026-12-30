"""How a case gets to its department: the first assignment, Accept, Transfer, and the decisions of the supervisor.

A new case waits (ASSIGNED, `accepted_at` empty) until its department accepts it or hands it to the department it belongs
to. A transfer keeps the number, the history, the submission date and the deadline. The supervisor decides when a case is
confidential, when it would go back to a department that had it, and after `assignment.max_transfers`; after such a
decision the department can only accept.

Every change is one transaction with its audit entries and messages (chain.in_one). It takes the database first and reads
the case after that, so of an accept and a transfer at the same moment only one succeeds."""
import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sqlmodel import Session, select

from app.core import citizen_photos, first_response, priority as adaptive, rework, tasks
from app.core.dates import aware
from app.core.lifecycle import placement_problem, works_of
from app.core.models.duplicates import fingerprint
from app.db.models import Alert, CaseTransfer, Grievance, GrievanceStatus as S, ReviewItem, StatusEvent
from app.domain.models import DomainConfig, Officer
from app.ledger import chain
from app.ledger.records import HumanRecord
from app.notify.channels import Notifier, OutgoingMessage
from app.notify.updates import announce
from app.privacy.redact import redact
from app.rules.questions import open_questions

WAITING = ("open", "info_requested")
UNPLACED = ("unidentified", "supervisor", "low_confidence", "sensitive")  # the last three: from before departments had logins
MOVABLE = (S.SUBMITTED, S.HUMAN_REVIEW, S.ASSIGNED, S.IN_PROGRESS, S.REOPENED)
WHY = {"confidential": "a confidential case leaves its department only when the supervisor agrees",
       "returned": "this department had the case before",
       "limit": "the case was transferred too often"}


class HandoverError(Exception):
    def __init__(self, status: int, message: str, rule: str = "RULE-8"):
        super().__init__(message)
        self.status, self.message, self.rule = status, message, rule


def confidential(g: Grievance) -> bool:
    return g.sensitive or g.identity_hiding


def waits(g: Grievance) -> bool:
    """For its department to accept it."""
    return g.status == S.ASSIGNED and g.officer_id is not None and g.accepted_at is None and g.assigned_at is not None


def pending(session: Session, gid: str) -> CaseTransfer | None:
    """A transfer the supervisor has not decided about yet."""
    return session.exec(select(CaseTransfer).where(CaseTransfer.grievance_id == gid, CaseTransfer.state == "asked").order_by(CaseTransfer.id.desc())).first()


def had_it(session: Session, gid: str) -> set[str]:
    return {d for a in session.exec(select(CaseTransfer).where(CaseTransfer.grievance_id == gid, CaseTransfer.state.in_(("done", "decided")))) if (d := a.from_department_id)}


def _name(domain: DomainConfig, department_id: str | None) -> str:
    d = domain.departments.get(department_id or "")
    return d.department_name if d else "nobody"


def _change(session: Session, gid: str, work: Callable):
    def alone(record):
        chain.take_database(session)
        g = session.get(Grievance, gid, populate_existing=True)
        if g is None:
            raise HandoverError(404, "grievance not found")
        return work(g, record)

    return chain.in_one(session, alone)


def _said(record, g: Grievance, user: str, tool: str, decision: str, note: str, now: datetime, session: Session, reason: str = "") -> None:
    """Every login can read an audit entry of its case; what somebody wrote about a confidential one is kept with the case."""
    first_response.by_a_person(session, g.id, user, tool, note, now)
    full = f"{note}: {reason}" if reason and not confidential(g) else f"{note} (reason kept with the case)" if reason else note
    record(HumanRecord(actor="HUMAN", user_id=user, timestamp=datetime.now(timezone.utc), tool=tool, record_id=g.id, decision=decision, note=full))


def _own(g: Grievance, me: Officer) -> None:
    if g.officer_id != me.officer_id:
        raise HandoverError(403, "only the department that has this case can do this")


# ---------------------------------------------------------------- giving a case to a department

def give(session: Session, domain: DomainConfig, g: Grievance, department_id: str, now: datetime, *, actor: str, user: str | None, note: str,
         category_id: str | None = None, final: bool = False) -> None:
    """The case belongs to this department from now on and waits for it to accept. Part of the caller's transaction."""
    from app.jobs.watchdog import reset_for_new_department

    was, before = g.status, g.officer_id
    if category_id and works_of(domain, department_id, g.taluka) and category_id != g.category_id:
        new_kind(session, domain, g, category_id)
    elif category_id and g.category_id is None:
        new_kind(session, domain, g, category_id)
    cat = domain.rule(g.category_id, g.taluka)
    g.chosen_department_id = department_id if cat is None or cat.responsible_department_id != department_id or before else None
    g.department_id = g.officer_id = department_id
    g.assigned_at, g.accepted_at, g.transfer_final = now, None, final
    if before and before != department_id:
        reset_for_new_department(session, g)
    if was != S.ASSIGNED or before != department_id:
        session.add(StatusEvent(grievance_id=g.id, from_status=was, to_status=S.ASSIGNED, actor=actor, user_id=user, note=note, at=now))
    g.status = S.ASSIGNED
    session.add(g)
    session.flush()
    tasks.case_moved(session, g, user or "assignment", now, actor=actor)


def new_kind(session: Session, domain: DomainConfig, g: Grievance, category_id: str) -> None:
    """Another kind of problem: what follows from the master changes with it. A protection is only ever added, and a
    deadline that was given to the citizen stays."""
    cat, first = domain.rule(category_id, g.taluka), g.category_id is None
    protect = (cat.sensitive and not g.sensitive) or (cat.identity_hiding and not g.identity_hiding)
    if first:  # until now it was treated as confidential because nobody knew what it is
        g.sensitive, g.identity_hiding = cat.sensitive, cat.identity_hiding
        if g.rework_due_at is None:
            g.due_at = aware(g.submitted_at) + timedelta(days=cat.sla_days)
        if open_questions(domain, cat, json.loads(g.answers_json or "{}")):  # the category brings questions nobody asked yet
            from app.core.closure_flow import notify_citizen

            notify_citizen(session, g, "policy_questions")
    else:
        g.sensitive, g.identity_hiding = g.sensitive or cat.sensitive, g.identity_hiding or cat.identity_hiding
    g.category_id, g.priority, g.policy_version = cat.category_id, cat.default_priority.value, domain.policy_version
    if protect or confidential(g):
        citizen_photos.wipe_case_locations(session, g.id)
    fingerprint(g, domain)
    if first:
        from app.core.processing import category_known

        category_known(session, g.id)


def _tell(session: Session, domain: DomainConfig, g: Grievance, event: str, now: datetime, record) -> None:
    Notifier.mock(session).notify_assignment(g)
    announce(session, domain, g, event, now=now, record=record)


def _settle_items(session: Session, gid: str, kinds: tuple[str, ...], state: str, user: str, now: datetime) -> None:
    for item in session.exec(select(ReviewItem).where(ReviewItem.grievance_id == gid, ReviewItem.kind.in_(kinds), ReviewItem.state.in_(WAITING))):
        item.state, item.decided_by, item.decided_at = state, user, now
        session.add(item)


# ---------------------------------------------------------------- what the department does

def accept(session: Session, domain: DomainConfig, gid: str, me: Officer, now: datetime, note: str = "") -> bool:
    """False when it had been accepted before: a second click changes nothing."""
    def work(g: Grievance, record) -> bool:
        _own(g, me)
        if g.accepted_at is not None and g.status != S.ASSIGNED:
            return False
        if g.status != S.ASSIGNED:
            raise HandoverError(409, f"this case is {g.status}; there is nothing to accept")
        if pending(session, gid):
            raise HandoverError(409, "the supervisor decides about the transfer first")
        accepted(session, g, me.officer_id, now, note)
        announce(session, domain, g, "accepted", now=now, record=record)
        _said(record, g, me.officer_id, "accept", "ACCEPTED", f"{g.department_id} accepted the case", now, session)
        return True

    return _change(session, gid, work)


def accepted(session: Session, g: Grievance, user: str, now: datetime, note: str = "") -> None:
    said = f": {redact(note.strip()).text}" if note.strip() else ""
    session.add(StatusEvent(grievance_id=g.id, from_status=g.status, to_status=S.IN_PROGRESS, actor="HUMAN", user_id=user, note=f"accepted by the department{said}", at=now))
    g.status, g.accepted_at, g.ai_unsure = S.IN_PROGRESS, now, False
    session.add(g)


def transfer(session: Session, domain: DomainConfig, gid: str, me: Officer, to: str, category_id: str | None, reason: str, now: datetime) -> CaseTransfer:
    """At once, or as a question to the supervisor (`state` asked)."""
    reason = redact(reason.strip()).text

    def work(g: Grievance, record) -> CaseTransfer:
        _own(g, me)
        if g.status != S.ASSIGNED or g.accepted_at is not None:
            raise HandoverError(409, "the case is accepted already; ask the supervisor to move it")
        if pending(session, gid):
            raise HandoverError(409, "the supervisor already decides about a transfer of this case")
        if g.transfer_final:
            raise HandoverError(409, "the supervisor chose this department; the case can only be accepted")
        if to == g.department_id:
            raise HandoverError(422, "the case is in this department already")
        if problem := placement_problem(domain, to, category_id or g.category_id, g.taluka):
            raise HandoverError(422, problem)
        frm, old, moves = g.department_id, g.category_id, g.transfers or 0
        why = "confidential" if confidential(g) else "returned" if to in had_it(session, gid) else "limit" if moves >= domain.assignment.max_transfers else None
        move = CaseTransfer(grievance_id=gid, from_department_id=frm, to_department_id=to, from_category_id=old, to_category_id=category_id or old, reason=reason,
                            by=me.officer_id, at=now, state="asked" if why else "done", why=why)
        session.add(move)
        session.flush()
        if why:
            _ask(session, domain, g, move, now)
            _said(record, g, me.officer_id, "transfer", "TRANSFER_ASKED", f"{frm} wants to hand the case to {to}; the supervisor decides, because {WHY[why]}", now, session, reason)
            return move
        g.transfers = moves + 1
        give(session, domain, g, to, now, actor="HUMAN", user=me.officer_id, note=f"moved from {_name(domain, frm)} to {_name(domain, to)}", category_id=category_id)
        move.to_category_id = g.category_id
        g.ai_unsure = False  # a person chose it
        if g.sensitive and not old == g.category_id:  # it became confidential with its new kind: the supervisor knows at once
            session.add(Alert(kind="confidential", grievance_id=gid, tier="Critical", created_at=now, message=f"{gid} is confidential now and was sent to {to}"))
        _reprioritise(session, domain, g, now, record)
        _tell(session, domain, g, "moved", now, record)
        _said(record, g, me.officer_id, "transfer", "TRANSFERRED", f"from {frm} to {to}" + (f", as {g.category_id}" if g.category_id != old else ""), now, session, reason)
        return move

    return _change(session, gid, work)


def _reprioritise(session: Session, domain: DomainConfig, g: Grievance, now: datetime, record) -> None:
    if g.category_id:
        adaptive.recalculate(session, domain, g, now, "transfer", "the case went to another department", record)


def _ask(session: Session, domain: DomainConfig, g: Grievance, move: CaseTransfer, now: datetime) -> None:
    text = f"{_name(domain, move.from_department_id)} wants to hand {g.id} to {_name(domain, move.to_department_id)}: {WHY[move.why]}"
    session.add_all([
        ReviewItem(kind="transfer", grievance_id=g.id, reason=text, created_at=now, payload_json=json.dumps(
            {"transfer_id": move.id, "from": move.from_department_id, "to": move.to_department_id, "category_id": move.to_category_id, "why": move.why})),
        StatusEvent(grievance_id=g.id, from_status=g.status, to_status=g.status, actor="HUMAN", user_id=move.by, note="the department asked the supervisor to move the case", at=now),
        Alert(kind="transfer_asked", grievance_id=g.id, tier="High", created_at=now, message=text)])
    Notifier.mock(session).send(OutgoingMessage(channel="email", recipient_ref=f"officer:{domain.accounts.supervisor_id}", template="transfer_asked",
                                                body=text + ". Please decide.", grievance_id=g.id, tier=(g.priority or "LOW").title()))


# ---------------------------------------------------------------- what the supervisor does

@dataclass(frozen=True)
class Secondary:
    """A part of the work for another department. It becomes a linked task; the case keeps one owner."""
    category_id: str
    description: str
    department_id: str | None = None
    after_primary: bool = False


def place(session: Session, domain: DomainConfig, gid: str, me: Officer, department_id: str, category_id: str | None, note: str, now: datetime, *,
          secondary: tuple[Secondary, ...] = (), feedback: str = "", fits: bool = True, new_kind: str = "") -> Grievance:
    """The supervisor chooses the department: for a complaint no department was found for, or to move any open case.
    Other departments that have a part of the work get linked tasks in the same step (Extension 03)."""
    from app.core import assessments, learning

    note, feedback, new_kind = (redact(x.strip()).text for x in (note, feedback, new_kind))

    def work(g: Grievance, record) -> Grievance:
        move = pending(session, gid)
        item = session.exec(select(ReviewItem).where(ReviewItem.grievance_id == gid, ReviewItem.kind.in_(UNPLACED), ReviewItem.state.in_(WAITING))).first()
        thought = json.loads(g.ranking_json or "[]")
        if item and learning.differs(domain, thought, department_id, category_id or g.category_id) and len(note) < 5:
            raise HandoverError(422, "say why you decide against the recommendation")
        _place(session, domain, g, me, department_id, category_id, note, now, record, final=move is not None, move=move)
        if secondary:
            _share(session, domain, g, me, secondary, now, record)
        said = assessments.close(session, gid, now)
        if item:
            learning.keep(session, domain, g, me.officer_id, now, cause=json.loads(item.payload_json or "{}").get("cause"), predictions=thought, assessments=said, reason=note,
                          secondary=[{"department_id": s.department_id or domain.rule(s.category_id, g.taluka).responsible_department_id, "category_id": s.category_id} for s in secondary],
                          feedback=feedback or None, fits=fits, new_kind=new_kind or None)
        return g

    return _change(session, gid, work)


def _share(session: Session, domain: DomainConfig, g: Grievance, me: Officer, secondary: tuple[Secondary, ...], now: datetime, record) -> None:
    cat = domain.rule(g.category_id, g.taluka)
    old = tasks.of_case(session, g.id)
    main = [] if any(t.primary for t in old) else [tasks.NewTask(key="main", category_id=g.category_id, department_id=g.department_id, description=cat.subcategory or cat.category)]
    first = next((t.id for t in old if t.primary), "main")
    parts = [tasks.NewTask(key=f"part{n}", category_id=s.category_id, department_id=s.department_id, description=redact(s.description).text, after=[first] if s.after_primary else [])
             for n, s in enumerate(secondary, 1)]
    tasks.create(tasks.Change(session, domain, record, me.officer_id, now), g.id, main + parts, [], len(old))


def _place(session: Session, domain: DomainConfig, g: Grievance, me: Officer, department_id: str, category_id: str | None, note: str, now: datetime, record, *,
           final: bool, move: CaseTransfer | None) -> None:
    if me.level < 2:
        raise HandoverError(403, "the supervisor decides this")
    if g.status not in MOVABLE:
        raise HandoverError(409, f"this case is {g.status}; it cannot be moved")
    if g.category_id is None and domain.rule(category_id, g.taluka) is None:
        raise HandoverError(422, "choose the type of problem")
    if problem := placement_problem(domain, department_id, category_id or g.category_id, g.taluka):
        raise HandoverError(422, problem)
    if department_id not in domain.officers:  # nobody could open it there
        raise HandoverError(409, "this department has no login")
    frm, old, same = g.department_id if g.officer_id else None, g.category_id, g.officer_id == department_id
    stays = same and (category_id or old) == old
    if stays and move is None and session.exec(select(ReviewItem.id).where(ReviewItem.grievance_id == g.id, ReviewItem.kind.in_(UNPLACED), ReviewItem.state.in_(WAITING))).first() is None:
        raise HandoverError(409, "the case is in this department already")
    if same and g.status not in (S.ASSIGNED, S.IN_PROGRESS):
        stays = False
    if move:
        move.state, move.decided_by, move.decided_at, move.note = ("refused" if same else "decided"), me.officer_id, now, note or None
        session.add(move)
    elif frm:
        session.add(CaseTransfer(grievance_id=g.id, from_department_id=frm, to_department_id=department_id, from_category_id=old, to_category_id=category_id or old,
                                 reason=note, by=me.officer_id, at=now, state="done"))
    said = "sent to the department by the supervisor" if frm is None else "the supervisor leaves the case with this department" if same else \
        f"moved from {_name(domain, frm)} to {_name(domain, department_id)} by the supervisor"
    if same:
        session.add(StatusEvent(grievance_id=g.id, from_status=g.status, to_status=g.status, actor="HUMAN", user_id=me.officer_id, note=said, at=now))
    if stays and move:  # it has to accept now, and gets the full time for it
        g.assigned_at, g.transfer_final = now, True
    elif not stays:
        give(session, domain, g, department_id, now, actor="HUMAN", user=me.officer_id, note=said, category_id=category_id, final=final)
    g.ai_unsure = False
    _settle_items(session, g.id, (*UNPLACED, "transfer", "reassign"), "approved", me.officer_id, now)
    if not stays:
        _reprioritise(session, domain, g, now, record)
    if same:
        Notifier.mock(session).notify_assignment(g)
    else:
        _tell(session, domain, g, "moved" if frm else "assigned", now, record)
    _said(record, g, me.officer_id, "assign", "PLACED" if frm is None else "TRANSFER_REFUSED" if same and move else "MOVED",
          f"{f'from {frm} ' if frm and not same else ''}to {department_id} as {g.category_id}" + (", final" if final else ""), now, session, note)


# ---------------------------------------------------------------- what people see

def may(session: Session, g: Grievance, me: Officer) -> list[str]:
    """The buttons. Every request is checked again."""
    if me.level >= 2:
        return ["place"] if g.status in MOVABLE else []
    if g.officer_id != me.officer_id or not waits(g) or pending(session, g.id):
        return []
    return ["accept"] if g.transfer_final else ["accept", "transfer"]


def view(session: Session, domain: DomainConfig, g: Grievance, me: Officer | None) -> dict:
    """For everybody who may open the case; reasons, scores and names of logins only for departments and the supervisor."""
    ask = pending(session, g.id)
    out = {"waiting": waits(g), "assigned_at": g.assigned_at, "accepted_at": g.accepted_at, "supervisor_decides": ask is not None}
    if me is None:
        return out
    moves = session.exec(select(CaseTransfer).where(CaseTransfer.grievance_id == g.id).order_by(CaseTransfer.id)).all()
    return {**out, "can": may(session, g, me), "final": bool(g.transfer_final), "ai_unsure": bool(g.ai_unsure) and g.accepted_at is None,
            "ranking": json.loads(g.ranking_json or "[]"), "transfers": g.transfers or 0, "max_transfers": domain.assignment.max_transfers,
            "accept_by": aware(g.assigned_at) + timedelta(hours=domain.assignment.accept_hours) if waits(g) else None, "original_due": rework.aware(g.due_at),
            "moves": [{"id": m.id, "from": m.from_department_id, "from_name": _name(domain, m.from_department_id), "to": m.to_department_id, "to_name": _name(domain, m.to_department_id),
                       "from_category_id": m.from_category_id, "to_category_id": m.to_category_id, "reason": m.reason, "by": m.by, "at": m.at, "state": m.state, "why": m.why,
                       "decided_by": m.decided_by, "decided_at": m.decided_at, "note": m.note} for m in moves]}
