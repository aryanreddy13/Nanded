"""Shared helpers for human actions: ledger entries (RULE-5) and status events."""
import json
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
from sqlmodel import Session

from app.core import citizen_photos
from app.core.first_response import by_a_person
from app.core.models.duplicates import fingerprint
from app.db.models import Grievance, GrievanceStatus, StatusEvent
from app.domain.models import DomainConfig
from app.ledger.chain import append
from app.ledger.records import HumanRecord
from app.rules.questions import open_questions


def log_human(session: Session, user: str, tool: str, record_id: str, decision: str, note: str | None = None) -> None:
    by_a_person(session, record_id, user, tool, note)
    append(session, HumanRecord(actor="HUMAN", user_id=user, timestamp=datetime.now(timezone.utc), tool=tool,
                                record_id=record_id, decision=decision, note=note))


def set_status(session: Session, g: Grievance, to: GrievanceStatus, user: str, note: str = "") -> None:
    if g.status != to:
        session.add(StatusEvent(grievance_id=g.id, from_status=g.status, to_status=to, actor="HUMAN", user_id=user, note=note))
        g.status = to
    session.add(g)


def set_category(session: Session, domain: DomainConfig, g: Grievance, category_id: str, user: str) -> None:
    """A person gives a category to a case the AI could not place. What the category decides follows from the master."""
    cat = domain.rule(category_id, g.taluka)
    if cat is None:
        raise HTTPException(400, "unknown category")
    if g.category_id == category_id:
        return
    if g.category_id is not None:
        raise HTTPException(409, "this case already has a category")
    g.category_id, g.department_id = cat.category_id, cat.responsible_department_id
    g.sensitive, g.identity_hiding, g.priority = cat.sensitive, cat.identity_hiding, cat.default_priority.value
    if g.rework_due_at is None:  # the original deadline of a reopened case is final
        g.due_at = g.submitted_at + timedelta(days=cat.sla_days)
    if cat.sensitive or cat.identity_hiding:
        citizen_photos.wipe_case_locations(session, g.id)
    g.policy_version = domain.policy_version
    fingerprint(g, domain)
    session.add(g)
    log_human(session, user, "category", g.id, "SET_CATEGORY", category_id)
    if open_questions(domain, cat, json.loads(g.answers_json or "{}")):  # the category brings questions nobody asked yet
        from app.core.closure_flow import notify_citizen  # imported here: closure_flow uses this module

        notify_citizen(session, g, "policy_questions")
