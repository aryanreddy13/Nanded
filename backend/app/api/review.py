import json
from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlmodel import Session, select

from app.agents.logging import log_ai
from app.api.deps import approver, build_deps, get_domain, get_session, is_supervisor, require_officer, require_user
from app.core.policy.engine import ActionKind, PolicyContext, ProposedAction, evaluate, to_proposed_action
from app.llm.schemas import AgentActionLLM
from app.api.human import log_human, set_category, set_status
from app.core.lifecycle import can_transition, human_choice_problem, pick_owner
from app.core import tasks
from app.core.incidents import LinkRefused, link, record_label
from app.db.models import Grievance, GrievanceStatus, ReviewItem, StatusEvent
from app.jobs.watchdog import open_load, reset_for_new_officer
from app.domain.models import DomainConfig, Officer
from app.notify.channels import Notifier, OutgoingMessage
from app.notify.confidential import notify_confidential
from app.notify.graph import trigger_notify
from app.notify.updates import announce
from app.rules.activate import settle

WAITING = ("open", "info_requested")
router = APIRouter(prefix="/api", tags=["review"])


@router.get("/review-queue", dependencies=[Depends(require_officer)])
def review_queue(kind: str | None = None, session: Session = Depends(get_session)) -> list[dict]:
    """Everything that still waits for a person. Asking for more information does not settle an item: it stays here."""
    q = select(ReviewItem).where(ReviewItem.state.in_(WAITING))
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
                                                         "officer_id": g.officer_id}})
    return out


class DecisionIn(BaseModel):
    decision: Literal["approve", "reject", "request_info"]
    note: str | None = Field(default=None, max_length=500)
    officer_id: str | None = None
    category_id: str | None = None  # for a case that has none yet


_STATE = {"approve": "approved", "reject": "rejected", "request_info": "info_requested"}


_SUPERVISOR_KINDS = ("supervisor", "reassign", "closure")


@router.post("/review/{item_id}/decision")
def decide(item_id: int, body: DecisionIn, request: Request, me: Officer = Depends(require_officer),
           session: Session = Depends(get_session), domain: DomainConfig = Depends(get_domain)) -> dict:
    user = me.officer_id
    item = session.get(ReviewItem, item_id)
    if item is None:
        raise HTTPException(404, "review item not found")
    if item.state not in WAITING:
        raise HTTPException(409, f"already decided: {item.state}")
    if item.kind in _SUPERVISOR_KINDS and not is_supervisor(me):
        raise HTTPException(403, {"rule_id": "RULE-8", "message": "a supervisor must decide this item"})
    g = session.get(Grievance, item.grievance_id)
    if item.kind == "dup":
        return _decide_dup(item, g, body, user, session, domain, request)
    if item.kind == "reassign":
        res = _decide_reassign(item, g, body, user, session, domain)
        if g is not None and _settle(request, session, g, domain):
            res = {**res, "grievance_status": g.status, "officer_id": g.officer_id}
        trigger_notify(request, item.grievance_id)
        if body.decision == "approve" and g is not None:
            notify_confidential(request.app, g, "assigned")
        return res
    if item.kind == "closure":
        res = _decide_closure(item, g, body, user, session, domain, request)
        if g is not None:
            _settle(request, session, g, domain)  # a rejected closure opens the case again, perhaps under newer rules
        trigger_notify(request, item.grievance_id)
        return res
    if body.decision == "approve" and g is not None:
        if body.category_id:
            set_category(session, domain, g, body.category_id, user)
        cat = domain.rule(g.category_id, g.taluka)
        if cat is None:
            raise HTTPException(409, "set a category before approving")
        payload = json.loads(item.payload_json or "{}")
        officer_id = body.officer_id or (payload.get("route") or {}).get("officer_id")
        if item.kind == "sensitive" and not officer_id and not g.officer_id:
            owner = pick_owner(domain, cat, g.taluka, open_load(session))
            if owner is None:
                raise HTTPException(409, f"no officer in {cat.responsible_department_id} can own this case; "
                                         "add one to the roster before approving")
            officer_id = owner.officer_id
        if not officer_id and not g.officer_id:  # approving would leave the case with nobody
            raise HTTPException(400, "choose the officer who will take this case")
        will_assign = bool(officer_id) or item.kind == "sensitive"
        if will_assign and g.status != GrievanceStatus.ASSIGNED and not can_transition(g.status, GrievanceStatus.ASSIGNED):
            raise HTTPException(409, f"case is {g.status}; cannot move to ASSIGNED")
        if officer_id:
            problem = human_choice_problem(domain, officer_id, cat, g.taluka, is_supervisor(me))
            if problem:
                raise HTTPException(400, problem)
            if g.officer_id and g.officer_id != officer_id:
                pd = evaluate(ProposedAction(kind=ActionKind.REASSIGN, actor="HUMAN", grievance_id=g.id,
                                             target_id=officer_id, approved_by=approver(me)),
                              PolicyContext(category=cat, status=g.status,
                                            require_supervisor_for_reassign=domain.require_supervisor_for_reassign))
                if not pd.allowed:
                    raise HTTPException(403, {"rule_id": pd.rule_id, "reason": pd.reason})
            if g.officer_id and g.officer_id != officer_id:
                reset_for_new_officer(session, g)
            g.officer_id = officer_id
        g.department_id = cat.responsible_department_id  # sensitive: the shield department from the master
        tasks.case_moved(session, g, user)
        if (g.officer_id or item.kind == "sensitive") and (g.status == GrievanceStatus.ASSIGNED or can_transition(g.status, GrievanceStatus.ASSIGNED)):
            set_status(session, g, GrievanceStatus.ASSIGNED, user, f"review approved ({item.kind})")
        if g.officer_id:
            Notifier.mock(session).notify_assignment(g)
            announce(session, domain, g, "assigned")
    # reject = the AI suggestion is rejected; the grievance itself is never rejected (RULE-3)
    item.state = _STATE[body.decision]
    item.decided_by = user
    item.decided_at = datetime.now(timezone.utc)
    session.add(item)
    log_human(session, user, f"review:{item.kind}", item.grievance_id, f"REVIEW_{body.decision.upper()}", body.note)
    session.commit()
    if g is not None and body.decision == "approve":
        _settle(request, session, g, domain)
    trigger_notify(request, item.grievance_id)
    if body.decision == "approve" and g is not None and g.officer_id:
        notify_confidential(request.app, g, "assigned")
    return {"id": item.id, "state": item.state, "grievance_status": g.status if g else None}


def _settle(request: Request, session: Session, g: Grievance, domain: DomainConfig) -> bool:
    """A policy may have come into force while the decision was being made: the case then follows the new one."""
    return settle(request.app.state.rules, session, g, domain.policy_version)


def _decide_reassign(item: ReviewItem, g: Grievance | None, body: DecisionIn, user: str, session: Session,
                     domain: DomainConfig) -> dict:
    """Watchdog suggestion (RULE-8): approving means a human picks the officer; the same jurisdiction, qualification
    and supervisor-approval checks as a manual reassignment apply. Reject keeps the current officer."""
    if g is None:
        raise HTTPException(409, "grievance no longer available")
    if body.decision == "approve":
        if not body.officer_id:
            payload = json.loads(item.payload_json or "{}")
            raise HTTPException(400, {"message": "choose the officer to reassign to (officer_id)",
                                      "eligible_officers": payload.get("eligible_officers", [])})
        cat = domain.rule(g.category_id, g.taluka)
        if cat is None:
            raise HTTPException(409, "set a category before reassigning")
        problem = human_choice_problem(domain, body.officer_id, cat, g.taluka, supervisor=True)
        if problem:
            raise HTTPException(400, problem)
        if body.officer_id != g.officer_id:
            pd = evaluate(ProposedAction(kind=ActionKind.REASSIGN, actor="HUMAN", grievance_id=g.id,
                                         target_id=body.officer_id, approved_by=user),
                          PolicyContext(category=cat, status=g.status,
                                        require_supervisor_for_reassign=domain.require_supervisor_for_reassign))
            if not pd.allowed:
                raise HTTPException(403, {"rule_id": pd.rule_id, "reason": pd.reason})
            previous = g.officer_id
            reset_for_new_officer(session, g)
            g.officer_id = body.officer_id
            tasks.case_moved(session, g, user)
            session.add(StatusEvent(grievance_id=g.id, from_status=g.status, to_status=g.status, actor="HUMAN",
                                    user_id=user, note=f"reassigned from {previous} to {body.officer_id}"))
            session.add(g)
            log_human(session, user, "assign", g.id, "REASSIGN",
                      f"from {previous} to {body.officer_id}, approved by {user}")
            Notifier.mock(session).notify_assignment(g)
            announce(session, domain, g, "assigned", tell_citizen=False)  # a new owner is no news to the citizen
    _close_item(session, item, body, user)
    log_human(session, user, "review:reassign", g.id, f"REVIEW_{body.decision.upper()}", body.note)
    session.commit()
    return {"id": item.id, "state": item.state, "grievance_status": g.status, "officer_id": g.officer_id}


def _decide_closure(item: ReviewItem, g: Grievance | None, body: DecisionIn, user: str, session: Session,
                    domain: DomainConfig, request: Request) -> dict:
    """Senior verification of a closure. approve: the fix is verified -> PROVISIONALLY_CLOSED (the citizen can still
    dispute). reject: not fixed -> the case stays open (a reject on an audited provisional close reopens it)."""
    from app.core import verification
    from app.core.closure_flow import provisionally_close, reopen

    if g is None:
        raise HTTPException(409, "grievance no longer available")
    clock = getattr(request.app.state, "clock", None)
    now = clock.now() if clock else datetime.now(timezone.utc)
    if body.decision == "approve" and user == g.officer_id:
        raise HTTPException(403, {"rule_id": "RULE-8", "message": "another supervisor must verify your own closure"})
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
    payload = json.loads(item.payload_json or "{}")
    fcaw_score = (payload.get("fcaw") or {}).get("score")
    incident_id = None
    if body.decision == "approve":
        try:
            incident_id = link(session, domain, other, g, user, request.app.state.profiles, request.app.state.tiers)
        except LinkRefused as e:
            raise HTTPException(403, {"rule_id": e.rule_id, "reason": e.reason})
        record_label(session, g.id, other.id, True, user, fcaw_score)
        log_human(session, user, "incidents", g.id, "LINK_INCIDENT",
                  f"linked {g.id} and {other.id} to {incident_id}" + (f"; {body.note}" if body.note else ""))
    elif body.decision == "reject":
        record_label(session, g.id, other.id, False, user, fcaw_score)
    _close_item(session, item, body, user)
    log_human(session, user, "review:dup", g.id, f"REVIEW_{body.decision.upper()}", body.note)
    session.commit()
    return {"id": item.id, "state": item.state, "grievance_status": g.status, "incident_id": incident_id}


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
    decision = evaluate(action, PolicyContext(category=cat, status=g.status, min_confidence=domain.min_confidence,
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
