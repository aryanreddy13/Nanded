"""Resolution Verification, Anti-Spoofing & Citizen-in-the-Loop Orchestrator (Extension 04).

Reuses the existing Grievance, ClosureReport, Evidence, ReviewItem, Alert, DepartmentTask (Extension 03),
ReworkDeadline (rework SLA), Notifier, and hash-chained Ledger models.

Non-negotiable invariants enforced here:
- Citizen silence NEVER closes a grievance (`CITIZEN_UNRESPONSIVE` escalates to human/field verification).
- AI never independently declares a physical repair successful (`RULE-3`, `RULE-7`).
- A rejected resolution NEVER creates a new grievance ID; it reopens the SAME grievance with a rework SLA.
- Duplicate citizen responses or repeated submissions never create duplicate rework cycles (`CitizenAnswer` PK).
- Missing EXIF/GPS/timestamp metadata is never treated as proof of fraud.
- Protected categories / citizens never receive exact GPS or internal risk reports (`RULE-6`).
"""
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from sqlalchemy import update
from sqlmodel import Session, select

from app.agents.logging import log_ai
from app.core import citizen_photos, closure_flow, rework, tasks
from app.core.closure_flow import citizen_ref, notify_citizen, open_closure_items, provisional_since, reopen, status_event
from app.core.dates import aware
from app.core.models.evidence import find_file, find_reuse, image_dhash, sha256_bytes, store
from app.db.models import (
    Alert,
    CitizenAnswer,
    ClosureReport,
    CycleState,
    DepartmentTask,
    Evidence,
    EvidenceCheck,
    FieldVerification,
    Grievance,
    GrievanceStatus,
    TaskStatus,
    VerificationCycle,
    VerificationEvent,
)
from app.domain.models import DomainConfig, Priority
from app.evidence import checks, metadata
from app.ledger import chain
from app.ledger.records import HumanRecord
from app.notify.channels import Notifier, OutgoingMessage
from app.notify.updates import announce
from app.privacy.redact import redact

OPEN_CYCLE_STATES = (
    CycleState.AWAITING_CITIZEN_CONFIRMATION.value,
    CycleState.VERIFICATION_REQUIRED.value,
    CycleState.CITIZEN_UNRESPONSIVE.value,
    CycleState.FIELD_VERIFICATION.value,
    CycleState.MORE_EVIDENCE_NEEDED.value,
)
ENDED_CYCLE_STATES = (
    CycleState.CITIZEN_CONFIRMED.value,
    CycleState.CITIZEN_REJECTED.value,
    CycleState.SUPERVISOR_APPROVED.value,
    CycleState.SUPERVISOR_REJECTED.value,
    CycleState.SUPERSEDED.value,
)


def _utc(t: datetime | None) -> datetime:
    if t is None:
        return datetime.now(timezone.utc)
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def _add_event(
    session: Session,
    cycle: VerificationCycle,
    kind: str,
    actor: str,
    user_id: str | None,
    note: str,
    now: datetime,
) -> VerificationEvent:
    ev = VerificationEvent(
        cycle_id=cycle.id,
        grievance_id=cycle.grievance_id,
        kind=kind,
        state=cycle.state,
        actor=actor,
        user_id=user_id,
        note=note[:500],
        at=now,
    )
    session.add(ev)
    return ev


def latest_cycle(session: Session, gid: str) -> VerificationCycle | None:
    return session.exec(
        select(VerificationCycle)
        .where(VerificationCycle.grievance_id == gid)
        .order_by(VerificationCycle.number.desc())
    ).first()


def cycles_of(session: Session, gid: str) -> list[VerificationCycle]:
    return list(
        session.exec(
            select(VerificationCycle)
            .where(VerificationCycle.grievance_id == gid)
            .order_by(VerificationCycle.number.desc())
        )
    )


def _current(session: Session, g: Grievance) -> VerificationCycle | None:
    """The newest cycle as it really is. The case is held until the caller commits, so of several answers that arrive
    at the same moment each one sees what the one before it did."""
    session.flush()
    tasks.hold(session, g.id)
    session.refresh(g)
    return session.exec(select(VerificationCycle).where(VerificationCycle.grievance_id == g.id).order_by(VerificationCycle.number.desc()),
                        execution_options={"populate_existing": True}).first()


def _open_cycle(session: Session, g: Grievance) -> VerificationCycle:
    cycle = _current(session, g)
    if cycle is None:
        raise ValueError("no verification cycle exists for this grievance")
    if cycle.state in ENDED_CYCLE_STATES:
        raise ValueError(f"cycle {cycle.number} has already ended ({cycle.state})")
    return cycle


def inspections(session: Session, cycle_id: int) -> list[FieldVerification]:
    return list(session.exec(select(FieldVerification).where(FieldVerification.cycle_id == cycle_id).order_by(FieldVerification.assigned_at)))


def _finish(session: Session, cycle: VerificationCycle, state: CycleState, by: str, now: datetime) -> None:
    """End a cycle. An inspection that is still under way is not needed any more."""
    cycle.state, cycle.ended_at, cycle.ended_by = state.value, now, by
    session.add(cycle)
    for fv in inspections(session, cycle.id):
        if fv.outcome is None:
            fv.outcome = "NOT_NEEDED"
            session.add(fv)
            _complete(session, fv.task_id, now)


def _complete(session: Session, task_id: str, now: datetime) -> None:
    task = session.get(DepartmentTask, task_id)
    if task is not None and task.status != TaskStatus.COMPLETED:
        task.status, task.completed_at, task.version = TaskStatus.COMPLETED, now, task.version + 1
        session.add(task)


def _human(session: Session, record, g: Grievance, user: str, tool: str, decision: str, fact: str, said: str = "") -> None:
    """Every officer can read the audit log, so what somebody wrote about a protected case is not repeated there."""
    note = f"{fact}: {said}" if said and not (g.sensitive or g.identity_hiding) else fact
    entry = HumanRecord(actor="HUMAN", user_id=user, timestamp=datetime.now(timezone.utc), tool=tool, record_id=g.id, decision=decision, note=note[:300])
    record(entry) if record else chain.append(session, entry)


def _tell_supervisors(session: Session, g: Grievance, cycle: VerificationCycle, kind: str, text: str, now: datetime) -> None:
    session.add(Alert(kind=kind, grievance_id=g.id, tier=(g.priority or "MEDIUM").title(), message=text, created_at=now))


def _spot_for(domain: DomainConfig, g: Grievance) -> checks.Spot | None:
    if g.lat is not None and g.lon is not None:
        return checks.Spot(lat=g.lat, lon=g.lon, km=domain.closure.geo_tolerance_km)
    return None


def _is_urgent_or_sensitive(domain: DomainConfig, g: Grievance) -> bool:
    if g.sensitive or g.identity_hiding:
        return True
    try:
        pri = Priority(g.priority)
    except ValueError:
        return False
    return pri in domain.verification.urgent_priorities


def _load_photos_from_evidence(root: Path, evs: list[Evidence], local_minutes: int) -> list[checks.Photo]:
    out: list[checks.Photo] = []
    for e in evs:
        p = find_file(root, e.grievance_id, e.sha256)
        if p is None or not p.exists():
            continue
        data = p.read_bytes()
        details = metadata.read_details(data, local_minutes)
        rep = (e.lat, e.lon) if e.lat is not None and e.lon is not None else None
        out.append(checks.Photo(data=data, ref=e.id, details=details, reported=rep))
    return out


def _read_citizen_before_photos(session: Session, root: Path, gid: str, local_minutes: int) -> list[checks.Photo]:
    out: list[checks.Photo] = []
    for cp in citizen_photos.of_case(session, gid):
        p = citizen_photos.path_of(root, cp.id)
        if not p.exists():
            continue
        data = p.read_bytes()
        details = metadata.read_details(data, local_minutes)
        rep = (cp.lat, cp.lon) if cp.lat is not None and cp.lon is not None else None
        out.append(checks.Photo(data=data, ref=None, details=details, reported=rep))
    return out


def open_cycle_on_report(
    session: Session,
    domain: DomainConfig,
    root: Path,
    g: Grievance,
    report: ClosureReport,
    evidence: list[Evidence],
    blobs: list[tuple[str, bytes, str | None]],
    reused: list[dict],
    *,
    reported_at: datetime | None,
    still_shows: bool | None,
    now: datetime,
    officer_id: str,
) -> tuple[VerificationCycle, dict]:
    """Create a VerificationCycle + EvidenceCheck + VerificationEvents for a newly submitted ClosureReport."""
    now = _utc(now)
    # Supersede any prior open cycle (e.g. MORE_EVIDENCE_NEEDED)
    for old in cycles_of(session, g.id):
        if old.state in OPEN_CYCLE_STATES:
            _finish(session, old, CycleState.SUPERSEDED, officer_id, now)
            _add_event(session, old, "ended", "HUMAN", officer_id, "superseded by a newer resolution submission", now)

    prev_cycles = cycles_of(session, g.id)
    next_num = (prev_cycles[0].number + 1) if prev_cycles else 1

    cycle = VerificationCycle(
        grievance_id=g.id,
        number=next_num,
        report_id=report.id,
        officer_id=officer_id,
        state=CycleState.VERIFICATION_REQUIRED.value,  # until somebody could ask the citizen: see `asked`
        opened_at=now,
        policy_version=domain.policy_version,
    )
    session.add(cycle)
    session.flush()

    after_photos: list[checks.Photo] = []
    before_photos: list[checks.Photo] = _read_citizen_before_photos(
        session, root, g.id, domain.utc_offset_minutes
    )
    for ev, (_name, data, stage) in zip(evidence, blobs):
        ev.cycle_id = cycle.id
        ev.stage = stage or ev.stage or "after"
        mt = metadata.media_type(data)
        details = metadata.read_details(data, domain.utc_offset_minutes) if mt and mt.startswith("image/") else None
        ev.media_type = mt
        if details is not None:
            ev.width = details.width
            ev.height = details.height
        if details is not None and not (g.sensitive or g.identity_hiding):  # RULE-6: never kept for a protected case
            ev.photo_lat = details.lat
            ev.photo_lon = details.lon
            ev.photo_taken_at = details.taken_at
            ev.device = details.device
            ev.software = details.software
        session.add(ev)
        rep = (ev.lat, ev.lon) if ev.lat is not None and ev.lon is not None else None
        photo = checks.Photo(data=data, ref=ev.id, details=details, reported=rep)
        if ev.stage == "before":
            before_photos.append(photo)
        elif ev.stage == "after":
            after_photos.append(photo)

    # Earlier resolution photos from previous cycles of THIS grievance
    cur_ids = {e.id for e in evidence if e.id is not None}
    earlier_evs = [
        e for e in session.exec(select(Evidence).where(Evidence.grievance_id == g.id)).all()
        if e.id not in cur_ids and (e.stage or "after") == "after"
    ]
    earlier_photos = _load_photos_from_evidence(root, earlier_evs, domain.utc_offset_minutes)

    cat = domain.rule(g.category_id, g.taluka)
    since = aware(g.submitted_at)
    cur_rw = rework.current(session, g)
    if cur_rw is not None:
        since = aware(cur_rw.opened_at)

    report_dict = checks.examine(
        after=after_photos,
        before=before_photos,
        earlier=earlier_photos,
        cfg=domain.verification,
        spot=_spot_for(domain, g),
        since=since,
        now=now,
        reported_at=reported_at,
        reused=reused,
        still_shows=still_shows,
        evidence_mode=cat.evidence_mode if cat else None,
        hide_positions=bool(g.sensitive or g.identity_hiding),
    )
    report_dict["grievance_id"] = g.id
    report_dict["cycle_id"] = cycle.id
    report_dict["evidence_refs"] = [e.id for e in evidence if e.id is not None]
    report_dict["blocking"] = checks.blocking(report_dict)

    result = report_dict["result"]
    cycle.result = result

    session.add(cycle)
    session.add(EvidenceCheck(
        cycle_id=cycle.id,
        grievance_id=g.id,
        result=result,
        report_json=json.dumps(report_dict, default=str),
        at=now,
    ))
    _add_event(session, cycle, "submitted", "HUMAN", officer_id, f"resolution report #{report.id} submitted", now)
    _add_event(
        session,
        cycle,
        "checked",
        "AI_SYSTEM",
        None,
        f"evidence check {result} (recommendation): {', '.join(report_dict['blocking']) or 'no blocking findings'}",
        now,
    )
    return cycle, report_dict


def asked(session: Session, domain: DomainConfig, g: Grievance, now: datetime, by: str | None = None) -> VerificationCycle:
    """The case was closed provisionally: from now on the citizen can answer. Whoever cannot or must not be waited for goes
    to a person at once: citizens who left no contact and, where the citizen is not the first to answer
    (`closure.approval`), urgent and protected cases and photos that raised a question, unless a senior officer (`by`) has just looked at them. A case from before verification existed gets its first cycle."""
    now, cycle = _utc(now), latest_cycle(session, g.id)
    if cycle is None or cycle.state in ENDED_CYCLE_STATES:
        cycle = VerificationCycle(grievance_id=g.id, number=(cycle.number + 1) if cycle else 1, officer_id=g.officer_id, state="", opened_at=now, policy_version=domain.policy_version)
        report = session.exec(select(ClosureReport).where(ClosureReport.grievance_id == g.id).order_by(ClosureReport.id.desc())).first()
        cycle.report_id = report.id if report else None
    why = (("the citizen cannot be reached" if citizen_ref(g) is None else None) if closure_flow.citizen_first(domain) else "the case is urgent or protected" if _is_urgent_or_sensitive(domain, g) else "the citizen cannot be reached" if citizen_ref(g) is None
           else f"the evidence check says {cycle.result}" if cycle.result not in (None, checks.PASS) and by is None else None)
    cycle.state = CycleState.VERIFICATION_REQUIRED.value if why else CycleState.AWAITING_CITIZEN_CONFIRMATION.value
    cycle.asked_at, cycle.asks, cycle.reminders_sent = now, (cycle.asks or 0) + 1, 0
    if why:
        cycle.escalated_at = now
    session.add(cycle)
    session.flush()
    if citizen_ref(g) is not None:
        _add_event(session, cycle, "asked", "AI_SYSTEM", None, "citizen asked to confirm or reject the repair", now)
    if why:
        _add_event(session, cycle, "escalated", "AI_SYSTEM", None, f"a person has to verify: {why}", now)
        _tell_supervisors(session, g, cycle, "verification_required", f"Verify the reported repair of {g.id}: {why}.", now)
    return cycle


def sent_back(session: Session, g: Grievance, by: str, note: str, now: datetime | None = None) -> None:
    """A senior officer did not accept the report of a case that is still open: a better one is needed."""
    cycle, now = latest_cycle(session, g.id), _utc(now)
    if cycle is not None and cycle.state in OPEN_CYCLE_STATES:
        cycle.state = CycleState.MORE_EVIDENCE_NEEDED.value
        session.add(cycle)
        _add_event(session, cycle, "more_evidence", "HUMAN", by, f"report not accepted: {note or 'not fixed'}", now)


def reopened(session: Session, g: Grievance, actor: str, by: str, reason: str, now: datetime) -> None:
    """Whoever reopened the case also ended the verification of the repair."""
    cycle = latest_cycle(session, g.id)
    if cycle is not None and cycle.state in OPEN_CYCLE_STATES:
        _finish(session, cycle, CycleState.CITIZEN_REJECTED if actor == "CITIZEN" else CycleState.SUPERVISOR_REJECTED, by, now)
        _add_event(session, cycle, "ended", actor, by, f"repair rejected: {reason}", now)


def record_citizen_answer(
    session: Session,
    domain: DomainConfig,
    g: Grievance,
    answer: str,
    who: str,
    reason: str = "",
    *,
    now: datetime | None = None,
) -> tuple[VerificationCycle | None, bool]:
    """Record ACCEPTED or REJECTED for the newest reported repair, once; part of the caller's transaction. Returns the
    cycle and whether this answer was the one that counted."""
    if answer not in ("ACCEPTED", "REJECTED"):
        raise ValueError(f"unsupported answer: {answer}")
    now, cycle = _utc(now), _current(session, g)
    if cycle is None or cycle.state in ENDED_CYCLE_STATES or session.get(CitizenAnswer, cycle.id) is not None:
        return cycle, False
    session.add(CitizenAnswer(cycle_id=cycle.id, grievance_id=g.id, answer=answer, reason=reason, by=who, at=now))
    yes = answer == "ACCEPTED"
    _finish(session, cycle, CycleState.CITIZEN_CONFIRMED if yes else CycleState.CITIZEN_REJECTED, who, now)
    _add_event(session, cycle, "answered", "CITIZEN", who, f"citizen accepted the repair ({reason or 'no feedback'})" if yes else f"citizen rejected the repair: {reason}", now)
    session.flush()
    return cycle, True


def tick_verifications(session: Session, domain: DomainConfig, now: datetime, deps=None) -> dict[str, int]:
    """Remind citizens at `reminder_hours`; after `dispute_window_hours` hand the case to a person. Silence never closes a
    case. Every case is a transaction of its own that first looks how it really is, so several servers do it once."""
    now, stats = _utc(now), {"reminders": 0, "unresponsive": 0, "escalated": 0}
    has_cycle = select(VerificationCycle.id).where(VerificationCycle.grievance_id == Grievance.id).exists()
    waiting = select(VerificationCycle.id).where(VerificationCycle.grievance_id == Grievance.id,
                                                 VerificationCycle.state == CycleState.AWAITING_CITIZEN_CONFIRMATION.value).exists()
    ids = list(session.exec(select(Grievance.id).where(Grievance.domain == domain.name, Grievance.status == GrievanceStatus.PROVISIONALLY_CLOSED, waiting | ~has_cycle)
                            .order_by(Grievance.id)))
    session.commit()
    for gid in ids:
        done = chain.in_one(session, lambda record, gid=gid: _tick_one(session, domain, gid, now, record))
        for k in done:
            stats[k] += 1
    return stats


def _tick_one(session: Session, domain: DomainConfig, gid: str, now: datetime, record) -> tuple[str, ...]:
    g = session.get(Grievance, gid)
    cycle = _current(session, g)
    if g.status != GrievanceStatus.PROVISIONALLY_CLOSED:
        return ()
    if cycle is None:
        cycle = asked(session, domain, g, provisional_since(session, g) or now)
    if cycle.state != CycleState.AWAITING_CITIZEN_CONFIRMATION:
        return ()
    log = SimpleNamespace(session=session, now=lambda: now, record=record)
    since = now - aware(cycle.asked_at or cycle.opened_at)
    if not closure_flow.citizen_first(domain) and _is_urgent_or_sensitive(domain, g):  # it became urgent while the citizen was asked
        cycle.state, cycle.escalated_at = CycleState.VERIFICATION_REQUIRED.value, now
        session.add(cycle)
        _add_event(session, cycle, "escalated", "AI_SYSTEM", None, "urgent or protected: a person verifies without waiting for the citizen", now)
        _tell_supervisors(session, g, cycle, "verification_required", f"Verify the reported repair of {gid}: the case is urgent or protected.", now)
        log_ai(log, tool="verification_watchdog", record_id=gid, decision="VERIFICATION_ESCALATED", confidence=1.0, summary="urgent or protected case handed to a person", policy_rule="EXT04-URGENT")
        return ("escalated",)
    if since >= timedelta(hours=domain.dispute_window_hours):
        cycle.state, cycle.unresponsive_at, cycle.escalated_at = CycleState.CITIZEN_UNRESPONSIVE.value, now, now
        session.add(cycle)
        notify_citizen(session, g, "closure_unresponsive")
        _add_event(session, cycle, "unresponsive", "AI_SYSTEM", None, f"no answer within {domain.dispute_window_hours} h; a person has to verify", now)
        _tell_supervisors(session, g, cycle, "verification_unresponsive", f"The citizen did not answer about {gid} (repair {cycle.number}). The case stays open until a person has verified it.", now)
        log_ai(log, tool="verification_watchdog", record_id=gid, decision="CITIZEN_UNRESPONSIVE_ESCALATED", confidence=1.0,
               summary=f"no answer within {domain.dispute_window_hours} h; case kept open for a person", policy_rule="EXT04-NO-SILENT-CLOSE")
        return ("unresponsive", "escalated")
    due = sum(since >= timedelta(hours=h) for h in domain.verification.reminder_hours)
    if due > cycle.reminders_sent:
        cycle.reminders_sent, cycle.last_reminder_at = due, now
        session.add(cycle)
        notify_citizen(session, g, "closure_reminder")
        _add_event(session, cycle, "reminder", "AI_SYSTEM", None, f"reminder {due} sent after {since.total_seconds() / 3600:.0f} h", now)
        log_ai(log, tool="verification_watchdog", record_id=gid, decision="CITIZEN_REMINDER", confidence=1.0, summary=f"reminder {due} about repair {cycle.number}", policy_rule="EXT04-REMIND")
        return ("reminders",)
    return ()


def may_inspect(domain: DomainConfig, g: Grievance, cycle: VerificationCycle, officer_id: str) -> str | None:
    """Why this officer cannot check the repair; None: they can."""
    o = domain.officers.get(officer_id)
    if o is None:
        return "unknown officer"
    if officer_id in (g.officer_id, cycle.officer_id):
        return "the repair must be checked by somebody who did not do it"
    if (g.sensitive or g.identity_hiding) and o.department_id != g.department_id:
        return "a protected case stays inside its department"
    if g.taluka and o.jurisdiction_talukas and g.taluka not in o.jurisdiction_talukas:
        return f"{officer_id} does not cover {g.taluka}"
    return None


def assign_field_verification(
    session: Session,
    domain: DomainConfig,
    g: Grievance,
    officer_id: str,
    assigned_by: str,
    note: str = "",
    *,
    now: datetime | None = None,
    record=None,
) -> FieldVerification:
    """Create a FieldVerification backed by an Extension 03 DepartmentTask (kind='field_verification')."""
    now, cycle = _utc(now), _open_cycle(session, g)
    if problem := may_inspect(domain, g, cycle, officer_id):
        raise ValueError(problem)
    if any(fv.outcome is None for fv in inspections(session, cycle.id)):
        raise ValueError("an inspection is already under way")
    officer, cat_id = domain.officers[officer_id], g.category_id or next(iter(domain.categories))
    num = tasks.next_number(session, g.id)
    task_id = f"{g.id}-T{num}"

    due = now + timedelta(days=domain.verification.inspection_days)
    task = DepartmentTask(
        id=task_id,
        grievance_id=g.id,
        number=num,
        category_id=cat_id,
        department_id=officer.department_id,
        officer_id=officer_id,
        description=note or f"Field verification for cycle {cycle.number} of {g.id}",
        mandatory=False,  # it checks the work and is no part of it: it never holds the citizen's answer back
        primary=False,
        kind=tasks.INSPECTION,
        follows_case=False,
        status=TaskStatus.READY.value,
        created_by=assigned_by,
        created_at=now,
        due_at=due,
    )
    session.add(task)
    fv = FieldVerification(
        task_id=task_id,
        cycle_id=cycle.id,
        grievance_id=g.id,
        assigned_by=assigned_by,
        assigned_at=now,
    )
    session.add(fv)
    cycle.state = CycleState.FIELD_VERIFICATION.value
    session.add(cycle)
    _add_event(session, cycle, "inspection", "HUMAN", assigned_by, f"field verification task {task_id} assigned to {officer_id}", now)
    Notifier.mock(session).send(OutgoingMessage(
        channel="email",
        recipient_ref=f"officer:{officer_id}",
        template="field_verification",
        body=f"Field verification task {task_id} assigned for grievance {g.id} (cycle {cycle.number}).",
        grievance_id=g.id,
        tier=(g.priority or "MEDIUM").title(),
    ))
    _human(session, record, g, assigned_by, "field_verification", "FIELD_VERIFICATION_ASSIGNED", f"{task_id} for {officer_id}")
    return fv


def record_field_outcome(
    session: Session,
    domain: DomainConfig,
    root: Path,
    g: Grievance,
    task_id: str,
    outcome: str,
    note: str,
    officer_id: str,
    blobs: list[tuple[str, bytes]] | None = None,
    *,
    now: datetime | None = None,
    record=None,
) -> FieldVerification:
    """What the inspector found, once: a finding is never changed afterwards."""
    now = _utc(now)
    if outcome not in ("RESOLVED", "NOT_RESOLVED", "INCONCLUSIVE"):
        raise ValueError("outcome must be RESOLVED, NOT_RESOLVED, or INCONCLUSIVE")
    cycle = _current(session, g)
    fv = session.get(FieldVerification, task_id, populate_existing=True)
    if fv is None or fv.grievance_id != g.id:
        raise KeyError("field verification task not found")
    if fv.outcome is not None or cycle is None or cycle.id != fv.cycle_id or cycle.state in ENDED_CYCLE_STATES:
        raise ValueError(f"this inspection has already ended ({fv.outcome or 'the repair was decided'})")
    _complete(session, task_id, now)
    fv.outcome, fv.note, fv.recorded_by, fv.recorded_at = outcome, note, officer_id, now
    session.add(fv)
    known = []
    for name, data in (blobs or []):
        digest, phash, mt = sha256_bytes(data), image_dhash(data), metadata.media_type(data)
        known += [r["grievance_id"] for r in find_reuse(session, digest, phash, g.id)]
        store(root, g.id, name, data)
        det = metadata.read_details(data, domain.utc_offset_minutes) if mt and mt.startswith("image/") else None
        e = Evidence(grievance_id=g.id, officer_id=officer_id, cycle_id=cycle.id, stage="inspection", sha256=digest, phash=phash, media_type=mt)
        if det:
            e.width, e.height = det.width, det.height
            if not (g.sensitive or g.identity_hiding):  # RULE-6
                e.photo_lat, e.photo_lon, e.photo_taken_at, e.device, e.software = det.lat, det.lon, det.taken_at, det.device, det.software
        session.add(e)
    cycle.state = CycleState.VERIFICATION_REQUIRED.value
    session.add(cycle)
    seen = f" (a photo is also known from {', '.join(sorted(set(known)))}: compare)" if known else ""
    _add_event(session, cycle, "inspected", "HUMAN", officer_id, f"inspection {task_id}: {outcome}{seen}. {note}", now)
    _tell_supervisors(session, g, cycle, "verification_required", f"The inspection of {g.id} is done ({outcome}). A supervisor decides.", now)
    _human(session, record, g, officer_id, "field_verification", f"FIELD_OUTCOME_{outcome}", f"{task_id}{seen}", note)
    return fv


def why_not_approve(session: Session, g: Grievance, cycle: VerificationCycle, supervisor_id: str) -> str | None:
    """Why this supervisor cannot close the case instead of the citizen; None: they can."""
    done = [fv for fv in inspections(session, cycle.id) if fv.recorded_at is not None]
    if supervisor_id in (cycle.officer_id, g.officer_id):
        return "independent review required: you cannot approve your own repair"
    if not done or done[-1].outcome != "RESOLVED":
        return "only an inspection that found the problem solved can take the place of the citizen's answer"
    if done[-1].recorded_by == supervisor_id:
        return "independent review required: you cannot approve your own inspection"
    if cycle.state == CycleState.FIELD_VERIFICATION:
        return "an inspection is under way"
    return None


def supervisor_decide(
    session: Session,
    domain: DomainConfig,
    g: Grievance,
    decision: str,
    supervisor_id: str,
    note: str = "",
    *,
    now: datetime | None = None,
    record=None,
) -> VerificationCycle:
    """Approve closes the case, reject reopens the same case with a rework deadline, request_more_evidence gives it back
    to its officer. Reject commits by itself (`reopen`); the others belong to the caller's transaction."""
    now, note = _utc(now), note.strip()
    if decision not in ("approve", "reject", "request_more_evidence"):
        raise ValueError("decision must be approve, reject, or request_more_evidence")
    if decision == "reject":
        def end() -> None:
            c = _open_cycle(session, g)
            _finish(session, c, CycleState.SUPERVISOR_REJECTED, supervisor_id, now)
            _add_event(session, c, "decided", "HUMAN", supervisor_id, f"supervisor rejected the repair: {note}", now)

        cycle = latest_cycle(session, g.id)
        if cycle is None or cycle.state in ENDED_CYCLE_STATES:
            raise ValueError("there is no reported repair to decide on")
        if not reopen(session, g, domain, supervisor_id, "HUMAN", f"supervisor rejected the repair: {note}", tool="verification_supervisor",
                      decision="SUPERVISOR_REJECTED", reason=None if g.sensitive or g.identity_hiding else note, now=now, also=end):
            raise ValueError("this repair was already decided")
        return latest_cycle(session, g.id)

    cycle = _open_cycle(session, g)
    items = open_closure_items(session, g, asked=True)
    if decision == "approve":
        if problem := why_not_approve(session, g, cycle, supervisor_id):
            raise ValueError(problem)
        _finish(session, cycle, CycleState.SUPERVISOR_APPROVED, supervisor_id, now)
        status_event(session, g, GrievanceStatus.CLOSED, "HUMAN", supervisor_id, "a supervisor accepted the repair after an inspection")
        g.closed_at = now
        session.add(g)
        _add_event(session, cycle, "decided", "HUMAN", supervisor_id, f"supervisor accepted the repair: {note}", now)
        announce(session, domain, g, "closed", now=now, record=record)
        _human(session, record, g, supervisor_id, "verification_supervisor", "SUPERVISOR_APPROVED", f"repair {cycle.number}", note)
    else:
        cycle.state = CycleState.MORE_EVIDENCE_NEEDED.value
        session.add(cycle)
        # A claimed closure would keep the officer from sending a better report. No rework: nobody said it is not repaired.
        status_event(session, g, GrievanceStatus.IN_PROGRESS, "HUMAN", supervisor_id, "a supervisor asked for more evidence")
        _add_event(session, cycle, "more_evidence", "HUMAN", supervisor_id, f"more evidence requested: {note}", now)
        if g.officer_id:
            Notifier.mock(session).send(OutgoingMessage(channel="email", recipient_ref=f"officer:{g.officer_id}", template="more_evidence",
                                                        body=f"More evidence is needed for the repair of {g.id}. Open the case to see what is missing.", grievance_id=g.id,
                                                        tier=(g.priority or "MEDIUM").title()))
        _human(session, record, g, supervisor_id, "verification_supervisor", "MORE_EVIDENCE_NEEDED", f"repair {cycle.number}", note)
    for item in items:
        item.state, item.decided_by, item.decided_at = "approved" if decision == "approve" else "info_requested", supervisor_id, now
        session.add(item)
    return cycle


def allowed(session: Session, g: Grievance, cycle: VerificationCycle | None, officer_id: str, supervisor: bool) -> list[str]:
    """What this officer may do now, for the buttons. Every request is checked again."""
    if cycle is None or cycle.state in ENDED_CYCLE_STATES or g.status == GrievanceStatus.CLOSED:
        return []
    fvs = inspections(session, cycle.id)
    running = next((fv for fv in fvs if fv.outcome is None), None)
    task = session.get(DepartmentTask, running.task_id) if running else None
    out = ["outcome"] if task and task.officer_id == officer_id else []
    if supervisor and cycle.state != CycleState.MORE_EVIDENCE_NEEDED:
        out += [a for a, yes in (("inspect", running is None), ("approve", why_not_approve(session, g, cycle, officer_id) is None), ("reject", True), ("more_evidence", True)) if yes]
    return out


def is_inspector(session: Session, gid: str, officer_id: str) -> bool:
    """Whoever is sent to look needs to see what was reported, also for a protected case."""
    return session.exec(select(DepartmentTask.id).where(DepartmentTask.grievance_id == gid, DepartmentTask.kind == tasks.INSPECTION, DepartmentTask.officer_id == officer_id,
                                                        DepartmentTask.status != TaskStatus.COMPLETED)).first() is not None


def verification_view(
    session: Session,
    domain: DomainConfig,
    g: Grievance,
    *,
    for_citizen: bool = False,
    link=None,
) -> dict[str, Any]:
    """Return verification cycles, explainable evidence reports, citizen feedback, field tasks, and event history.

    Privacy (RULE-6): citizens and sensitive cases never receive exact GPS coordinates, device metadata, or
    internal risk reports. `link`: makes the address of a photo; a citizen of a protected case gets words only.
    """
    protected = bool(g.sensitive or g.identity_hiding)
    hide = for_citizen or protected
    rows = cycles_of(session, g.id)
    out_cycles = []
    for c in rows:
        report_obj = session.get(ClosureReport, c.report_id) if c.report_id else None
        ev_check = session.exec(
            select(EvidenceCheck).where(EvidenceCheck.cycle_id == c.id).order_by(EvidenceCheck.id.desc())
        ).first()
        ans = session.get(CitizenAnswer, c.id)
        fvs = list(session.exec(select(FieldVerification).where(FieldVerification.cycle_id == c.id)))
        evs = [] if for_citizen and protected else list(session.exec(select(Evidence).where(Evidence.cycle_id == c.id).order_by(Evidence.id)))
        if for_citizen:  # an inspector's photos and other documents are internal
            evs = [e for e in evs if e.stage in (None, "before", "after")]
        events = list(
            session.exec(
                select(VerificationEvent)
                .where(VerificationEvent.cycle_id == c.id)
                .order_by(VerificationEvent.id)
            )
        )
        check_data = None
        if ev_check and not for_citizen:
            check_data = json.loads(ev_check.report_json)
            if hide and isinstance(check_data, dict):
                for f in check_data.get("files", []):
                    f["km"] = None
                    f["device"] = None
        out_cycles.append({
            "id": c.id,
            "number": c.number,
            "state": c.state,
            "result": None if for_citizen else c.result,
            "opened_at": c.opened_at,
            "asked_at": c.asked_at,
            "reminders_sent": c.reminders_sent,
            "last_reminder_at": c.last_reminder_at,
            "unresponsive_at": c.unresponsive_at,
            "escalated_at": c.escalated_at,
            "ended_at": c.ended_at,
            "policy_version": c.policy_version,
            "report": {
                "id": report_obj.id,
                "officer_id": None if for_citizen else report_obj.officer_id,
                "action_text": redact(report_obj.action_text).text if for_citizen else report_obj.action_text,
                "created_at": report_obj.created_at,
            } if report_obj else None,
            "evidence": [
                {
                    "id": e.id,
                    "stage": e.stage or "after",
                    "media_type": e.media_type,
                    "sha256": None if for_citizen else e.sha256,
                    "uploaded_at": e.uploaded_at,
                    "url": link("e", e.id) if link and (e.media_type or "").startswith("image/") else None,
                    **({} if hide else {
                        "width": e.width,
                        "height": e.height,
                        "photo_lat": e.photo_lat,
                        "photo_lon": e.photo_lon,
                        "photo_taken_at": e.photo_taken_at,
                        "device": e.device,
                        "software": e.software,
                    }),
                }
                for e in evs
            ],
            "report_check": check_data,
            "citizen_answer": {
                "answer": ans.answer,
                "reason": ans.reason,
                "at": ans.at,
            } if ans else None,
            "field_verifications": [
                {
                    "task_id": fv.task_id,
                    "assigned_at": fv.assigned_at,
                    "outcome": fv.outcome,
                    "note": None if for_citizen else fv.note,
                    "recorded_at": fv.recorded_at,
                    **({} if for_citizen else {"assigned_by": fv.assigned_by, "recorded_by": fv.recorded_by}),
                }
                for fv in fvs
            ],
            "events": [
                {
                    "kind": ev.kind,
                    "state": ev.state,
                    "actor": ev.actor,
                    "note": ev.note,
                    "at": ev.at,
                }
                for ev in events
            ] if not for_citizen else [],
        })
    return {
        "complaint": {
            "description": None if protected else g.description_redacted,
            "submitted_at": g.submitted_at,
            "photos": [link("c", p.id) for p in citizen_photos.of_case(session, g.id)] if link and not (for_citizen and protected) else [],
        },
        "grievance_id": g.id,
        "status": g.status,
        "latest_state": rows[0].state if rows else None,
        "cycles": out_cycles,
        "label": "recommendation",
    }
