import json
from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlmodel import Session, select

from app.agents.logging import log_ai
from app.api.deps import build_deps, get_domain, get_session, is_supervisor, require_officer, require_user
from app.core.policy.engine import PolicyContext, evaluate, to_proposed_action
from app.llm.schemas import AgentActionLLM
from app.api.human import log_human
from app.core import handover, same_problem
from app.core.own_work import involved, own_cases
from app.core.incidents import LinkRefused, link, record_label
from app.db.models import Grievance, GrievanceStatus, ReviewItem
from app.domain.models import DomainConfig, Officer
from app.notify.channels import Notifier, OutgoingMessage
from app.notify.confidential import notify_confidential
from app.notify.graph import trigger_notify
from app.rules.activate import settle

WAITING = ("open", "info_requested")
router = APIRouter(prefix="/api", tags=["review"])


@router.get("/review-queue")
def review_queue(kind: str | None = None, me: Officer = Depends(require_officer), session: Session = Depends(get_session)) -> list[dict]:
    """Everything that still waits for a person. Asking for more information does not settle an item: it stays here. A department
    gets the possible duplicates of its own cases; the rest is for the supervisor."""
    q = select(ReviewItem).where(ReviewItem.state.in_(WAITING))
    if not is_supervisor(me):
        q = q.where(ReviewItem.kind == "dup", ReviewItem.grievance_id.in_(select(Grievance.id).where(own_cases(me.officer_id))))
    if kind:
        q = q.where(ReviewItem.kind == kind)
    out = []
    for item in session.exec(q.order_by(ReviewItem.id)):
        g = session.get(Grievance, item.grievance_id)
        out.append({"id": item.id, "kind": item.kind, "grievance_id": item.grievance_id, "reason": item.reason, "state": item.state,
                    "asked_by": item.decided_by, "asked_at": item.decided_at,
                    "created_at": item.created_at, "payload": json.loads(item.payload_json or "{}"),
                    "grievance": None if g is None else {"status": g.status, "category_id": g.category_id,
                                                         "priority": g.priority, "sensitive": g.sensitive,
                                                         "department_id": g.officer_id}})
    return same_problem.with_people(session, out)


class DecisionIn(BaseModel):
    decision: Literal["approve", "reject", "request_info"]
    note: str | None = Field(default=None, max_length=500)
    department_id: str | None = None  # for an unidentified complaint or a transfer; without one: as it was asked
    category_id: str | None = None


_STATE = {"approve": "approved", "reject": "rejected", "request_info": "info_requested"}




@router.post("/review/{item_id}/decision")
def decide(item_id: int, body: DecisionIn, request: Request, me: Officer = Depends(require_officer),
           session: Session = Depends(get_session), domain: DomainConfig = Depends(get_domain)) -> dict:
    user = me.officer_id
    item = session.get(ReviewItem, item_id)
    if item is None:
        raise HTTPException(404, "review item not found")
    if item.state not in WAITING:
        raise HTTPException(409, f"already decided: {item.state}")
    g = session.get(Grievance, item.grievance_id)
    if not is_supervisor(me) and (item.kind != "dup" or g is None or not involved(session, g, me)):
        raise HTTPException(403, {"rule_id": "RULE-8", "message": "the supervisor decides this"})
    if item.kind == "dup":
        return _decide_dup(item, g, body, user, session, domain, request)
    if item.kind == "closure":
        res = _decide_closure(item, g, body, user, session, domain, request)
        if g is not None:
            _settle(request, session, g, domain)  # a rejected closure opens the case again, perhaps under newer rules
        trigger_notify(request, item.grievance_id)
        return res
    if g is None:
        raise HTTPException(409, "grievance no longer available")
    now = _now(request)
    move = handover.pending(session, g.id) if item.kind == "transfer" else None
    if item.kind == "transfer" and move is None:
        raise HTTPException(409, "this transfer was decided already")
    if body.decision == "request_info":
        _close_item(session, item, body, user)
        log_human(session, user, f"review:{item.kind}", g.id, "REVIEW_REQUEST_INFO", body.note)
        session.commit()
    elif body.decision == "reject" and move is None:  # an unidentified complaint cannot be refused (RULE-3)
        raise HTTPException(409, "choose the department for this complaint")
    else:  # rejected: the case stays where it is, and its department accepts it
        to = body.department_id or (move and (move.to_department_id if body.decision == "approve" else move.from_department_id))
        if not to and body.decision == "approve" and domain.rule(g.category_id, g.taluka):  # its category names the department
            to = g.department_id
        if not to:
            raise HTTPException(400, "choose the department for this complaint")
        category = body.category_id or (move.to_category_id if move and body.decision == "approve" and to == move.to_department_id else None)
        handover.place(session, domain, g.id, me, to, category, body.note or "", now)
        _settle(request, session, g, domain)
        notify_confidential(request.app, g, "assigned")
    trigger_notify(request, item.grievance_id)
    session.refresh(item)
    return {"id": item.id, "state": item.state, "grievance_status": g.status, "department_id": g.department_id}


def _now(request: Request) -> datetime:
    clock = getattr(request.app.state, "clock", None)
    return clock.now() if clock else datetime.now(timezone.utc)


def _settle(request: Request, session: Session, g: Grievance, domain: DomainConfig) -> bool:
    """A policy may have come into force while the decision was being made: the case then follows the new one."""
    return settle(request.app.state.rules, session, g, domain.policy_version)


def _decide_closure(item: ReviewItem, g: Grievance | None, body: DecisionIn, user: str, session: Session,
                    domain: DomainConfig, request: Request) -> dict:
    """The supervisor's verification of a closure. approve: the fix is verified -> PROVISIONALLY_CLOSED (the citizen can still
    dispute). reject: not fixed -> the case stays open (a reject on an audited provisional close reopens it)."""
    from app.core import verification
    from app.core.closure_flow import provisionally_close, reopen

    if g is None:
        raise HTTPException(409, "grievance no longer available")
    now = _now(request)
    if body.decision == "approve" and user == g.officer_id:
        raise HTTPException(403, {"rule_id": "RULE-8", "message": "who did the work cannot verify it"})
    if body.decision == "approve" and g.status == GrievanceStatus.IN_PROGRESS:
        provisionally_close(session, g, domain, "HUMAN", user, f"closure verified by {user}" +
                            (f": {body.note}" if body.note else ""), now)
    elif body.decision == "reject":
        if g.status == GrievanceStatus.PROVISIONALLY_CLOSED:
            if not reopen(session, g, domain, user, "HUMAN", f"audit rejected the closure: {body.note or 'not fixed'}",
                          tool="review:closure", decision="REVIEW_REJECT", reason=body.note, now=now,
                          also=lambda: _close_item(session, item, body, user)):
                raise HTTPException(409, "this closure was already answered")
            return {"id": item.id, "state": item.state, "grievance_status": g.status}
        verification.sent_back(session, g, user, body.note or "", now)
        if g.officer_id:
            Notifier.mock(session).send(OutgoingMessage(
                channel="email", recipient_ref=f"officer:{g.officer_id}", template="closure_rejected",
                body=f"Closure of {g.id} was not accepted: {body.note or 'not fixed'}.", grievance_id=g.id,
                tier=g.priority.title()))
    elif body.decision == "request_info" and g.status == GrievanceStatus.IN_PROGRESS:
        verification.sent_back(session, g, user, body.note or "more information needed", now)
    if item.state in WAITING:
        _close_item(session, item, body, user)
    log_human(session, user, "review:closure", g.id, f"REVIEW_{body.decision.upper()}", body.note)
    session.commit()
    return {"id": item.id, "state": item.state, "grievance_status": g.status}


def _close_item(session: Session, item: ReviewItem, body: DecisionIn, user: str) -> None:
    item.state = _STATE[body.decision]
    item.decided_by = user
    item.decided_at = datetime.now(timezone.utc)
    session.add(item)


def _decide_dup(item: ReviewItem, g: Grievance | None, body: DecisionIn, user: str, session: Session,
                domain: DomainConfig, request: Request) -> dict:
    """approve: HUMAN links both to one incident (RULE-4: link, never merge). reject: negative label, no link.
    Either verdict is kept as a DupLabel for calibration."""
    other = session.get(Grievance, item.related_id) if item.related_id else None
    if g is None or other is None:
        raise HTTPException(409, "duplicate pair no longer available")
    main_case_id, payload = None, json.loads(item.payload_json or "{}")
    fcaw_score = (payload.get("fcaw") or {}).get("score")
    incident_id = None
    if body.decision == "approve":
        try:
            incident_id = link(session, domain, other, g, user, request.app.state.profiles, request.app.state.tiers)
        except LinkRefused as e:
            raise HTTPException(403, {"rule_id": e.rule_id, "reason": e.reason})
        now = request.app.state.clock.now() if getattr(request.app.state, "clock", None) else datetime.now(timezone.utc)
        main_case_id = same_problem.link_cases(session, domain, other, g, user, now)
        record_label(session, g.id, other.id, True, user, fcaw_score)
        log_human(session, user, "incidents", g.id, "LINK_INCIDENT",
                  f"linked {g.id} and {other.id} to {incident_id}" + (f"; {body.note}" if body.note else ""))
    elif body.decision == "reject":
        record_label(session, g.id, other.id, False, user, fcaw_score)
    _close_item(session, item, body, user)
    log_human(session, user, "review:dup", g.id, f"REVIEW_{body.decision.upper()}", body.note)
    session.commit()
    return {"id": item.id, "state": item.state, "grievance_status": g.status, "incident_id": incident_id, "main_case_id": main_case_id}


@router.post("/review/{gid}/ai-suggest")
def ai_suggest(gid: str, body: AgentActionLLM, request: Request, user: str = Depends(require_user),
               session: Session = Depends(get_session), domain: DomainConfig = Depends(get_domain)) -> dict:
    """Demo-only: feed an AI-proposed action through the policy engine. Nothing is executed here; the
    decision (allowed or refused) is logged as AI_SYSTEM so the refusal is visible in the ledger."""
    if not request.app.state.settings.demo_mode:
        raise HTTPException(404, "not found")
    g = session.get(Grievance, gid)
    if g is None:
        raise HTTPException(404, "grievance not found")
    cat = domain.rule(g.category_id, g.taluka)
    if cat is None:
        raise HTTPException(409, "grievance has no category")
    action = to_proposed_action(body, gid)
    decision = evaluate(action, PolicyContext(category=cat, status=g.status, min_confidence=domain.min_confidence, has_owner=g.officer_id is not None,
                                              require_supervisor_for_reassign=domain.require_supervisor_for_reassign))
    deps = build_deps(request, session)
    log_ai(deps, tool="ai_suggest", record_id=gid, decision="ALLOWED_AS_SUGGESTION" if decision.allowed else "REFUSED",
           confidence=body.confidence, summary=f"AI proposed {body.action}: {decision.reason}", policy_rule=decision.rule_id,
           model=getattr(request.app.state.llm, "model", "unknown"))
    log_human(session, user, "ai_suggest_trigger", gid, "TRIGGERED_AI_SUGGESTION", body.action)
    session.commit()
    if not decision.allowed:
        raise HTTPException(403, {"rule_id": decision.rule_id, "reason": decision.reason})
    return {"allowed": True, "rule_id": decision.rule_id, "note": "recorded as a suggestion; a human acts on it"}
