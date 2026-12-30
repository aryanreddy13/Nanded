"""Accept, Transfer, and the supervisor's choice of a department (app/core/handover.py)."""
import json
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, field_validator
from sqlmodel import Session, select

from app.api.deps import get_domain, get_session, require_officer, require_supervisor
from app.api.grievances import CitizenIn, _citizen, _load, _now
from app.core import assessments, citizen_questions, first_response, handover, learning, processing, same_problem
from app.core.lifecycle import works_of
from app.core.own_work import involved
from app.db.models import Grievance, ReviewItem
from app.domain.models import DomainConfig, Officer
from app.notify.confidential import notify_confidential
from app.notify.graph import trigger_notify
from app.rules.activate import settle

router = APIRouter(prefix="/api", tags=["handover"])


def _said(v: str | None) -> str | None:
    return v.strip() if v else v


class AcceptIn(BaseModel):
    note: str | None = Field(default=None, max_length=500)


class TransferIn(BaseModel):
    department_id: str = Field(min_length=1, max_length=20)
    category_id: str | None = Field(default=None, max_length=20)
    reason: str = Field(max_length=500)

    @field_validator("reason")
    @classmethod
    def _why(cls, v: str) -> str:
        if len(v.strip()) < 5:
            raise ValueError("say why the case belongs to the other department")
        return v.strip()


class SecondaryIn(BaseModel):
    category_id: str = Field(min_length=1, max_length=20)
    department_id: str | None = Field(default=None, max_length=20)
    description: str = Field(min_length=5, max_length=500)
    after_primary: bool = False


class PlaceIn(BaseModel):
    department_id: str = Field(min_length=1, max_length=20)
    category_id: str | None = Field(default=None, max_length=20)
    note: str | None = Field(default=None, max_length=500)
    secondary: list[SecondaryIn] = Field(default_factory=list, max_length=8)
    feedback: str | None = Field(default=None, max_length=500)  # for later, about the recommendation
    fits: bool = True  # False: no kind of problem really fits; `new_kind` says what it is
    new_kind: str | None = Field(default=None, max_length=80)


class AskIn(BaseModel):
    department_ids: list[str] = Field(min_length=1, max_length=8)
    question: str = Field(min_length=5, max_length=500)


class AssessIn(BaseModel):
    verdict: Literal["owner", "part", "not_ours"]
    finding: str = Field(min_length=5, max_length=1000)
    evidence: str = Field(default="", max_length=500)
    action: str = Field(default="", max_length=500)
    after: list[str] = Field(default_factory=list, max_length=8)


class QuestionIn(BaseModel):
    question: str = Field(min_length=5, max_length=500)


class CitizenAnswerIn(CitizenIn):
    answer: str = Field(min_length=2, max_length=1000)


def _answer(request: Request, session: Session, domain: DomainConfig, gid: str, me: Officer) -> dict:
    g = _load(session, gid)
    settle(request.app.state.rules, session, g, domain.policy_version)  # a new policy may have come into force meanwhile
    trigger_notify(request, gid)
    return {"grievance_id": gid, "status": g.status, "department_id": g.department_id, "officer_id": g.officer_id, "category_id": g.category_id,
            "handover": handover.view(session, domain, g, me if involved(session, g, me) else None)}


@router.post("/grievances/{gid}/accept")
def accept(gid: str, body: AcceptIn, request: Request, me: Officer = Depends(require_officer), session: Session = Depends(get_session),
           domain: DomainConfig = Depends(get_domain)) -> dict:
    """The department takes the case; its work begins."""
    if handover.accept(session, domain, gid, me, _now(request), body.note or ""):
        notify_confidential(request.app, _load(session, gid), "accepted")
    return _answer(request, session, domain, gid, me)


@router.post("/grievances/{gid}/transfer")
def transfer(gid: str, body: TransferIn, request: Request, me: Officer = Depends(require_officer), session: Session = Depends(get_session),
             domain: DomainConfig = Depends(get_domain)) -> dict:
    """The case belongs to another department. `state` asked: the supervisor decides, and says why."""
    move = handover.transfer(session, domain, gid, me, body.department_id, body.category_id, body.reason, _now(request))
    out = {"state": move.state, "why": handover.WHY.get(move.why or "")}
    if move.state == "done":
        notify_confidential(request.app, _load(session, gid), "transferred")
    return {**_answer(request, session, domain, gid, me), **out}


@router.patch("/grievances/{gid}/assign")
def place(gid: str, body: PlaceIn, request: Request, me: Officer = Depends(require_officer), session: Session = Depends(get_session),
          domain: DomainConfig = Depends(get_domain)) -> dict:
    """The supervisor chooses the department: of an unidentified complaint, of a transfer that was asked for, or of any open case."""
    handover.place(session, domain, gid, me, body.department_id, body.category_id, body.note or "", _now(request), feedback=body.feedback or "", fits=body.fits,
                   new_kind=body.new_kind or "", secondary=tuple(handover.Secondary(**s.model_dump()) for s in body.secondary))
    notify_confidential(request.app, _load(session, gid), "assigned")
    return _answer(request, session, domain, gid, me)


@router.get("/grievances/{gid}/places")
def places(gid: str, me: Officer = Depends(require_officer), session: Session = Depends(get_session), domain: DomainConfig = Depends(get_domain)) -> list[dict]:
    """Every department with the kinds of problem it is responsible for where the case is. `any_work`: it owns none, so a
    case keeps the kind it has."""
    g = _load(session, gid)
    if not involved(session, g, me):
        raise HTTPException(403, "another department has this case")
    return [{"department_id": d.department_id, "name": d.department_name, "has_it": d.department_id == g.officer_id,
             "any_work": not (works := works_of(domain, d.department_id, g.taluka)),
             "works": [{"category_id": c.category_id, "name": f"{c.category} / {c.subcategory}" if c.subcategory else c.category, "confidential": c.sensitive or c.identity_hiding} for c in works]}
            for d in sorted(domain.departments.values(), key=lambda d: d.department_name)]


@router.post("/grievances/{gid}/assessments")
def ask_departments(gid: str, body: AskIn, request: Request, me: Officer = Depends(require_officer), session: Session = Depends(get_session),
                    domain: DomainConfig = Depends(get_domain)) -> dict:
    """The supervisor asks several departments at once whether a complaint is theirs."""
    assessments.ask(session, domain, gid, me, body.department_ids, body.question, _now(request))
    trigger_notify(request, gid)
    return assessments.view(session, domain, _load(session, gid))


@router.post("/grievances/{gid}/assessments/answer")
def assess(gid: str, body: AssessIn, request: Request, me: Officer = Depends(require_officer), session: Session = Depends(get_session),
           domain: DomainConfig = Depends(get_domain)) -> dict:
    assessments.answer(session, domain, gid, me, body.verdict, body.finding, body.evidence, body.action, body.after, _now(request))
    trigger_notify(request, gid)
    return {"grievance_id": gid, "answered": True}


@router.get("/assessments")
def asked_of_me(me: Officer = Depends(require_officer), session: Session = Depends(get_session), domain: DomainConfig = Depends(get_domain)) -> list[dict]:
    """What this department was asked about and the supervisor has not decided yet."""
    return same_problem.with_people(session, assessments.for_department(session, domain, me))


@router.post("/grievances/{gid}/ask-citizen")
def ask_citizen(gid: str, body: QuestionIn, request: Request, me: Officer = Depends(require_officer), session: Session = Depends(get_session)) -> dict:
    qid = citizen_questions.ask(session, gid, me, body.question, _now(request))
    trigger_notify(request, gid)
    return {"grievance_id": gid, "id": qid}


@router.post("/grievances/{gid}/ask-citizen/{qid}/answer")
def citizen_answers(gid: str, qid: int, body: CitizenAnswerIn, request: Request, session: Session = Depends(get_session), domain: DomainConfig = Depends(get_domain)) -> dict:
    who = _citizen(_load(session, gid), body, request)
    citizen_questions.answer(session, domain, gid, qid, who, body.answer, _now(request))
    trigger_notify(request, gid)
    return {"grievance_id": gid, "answered": True}


@router.get("/learning/proposals", dependencies=[Depends(require_supervisor)])
def proposals(session: Session = Depends(get_session), domain: DomainConfig = Depends(get_domain)) -> list[dict]:
    """Corrections that repeat, for a person to read. Nothing changes by itself: a new category or rule is a policy update."""
    return learning.proposals(session, domain)


def _next_steps(cause: str | None, row: dict) -> list[str]:
    """What usually helps, in this order. Keys of texts the screen has in every language."""
    asked, rec = row["assessments"]["asked"], row["assessments"]["recommended"]
    out = ["emergency"] if row["emergency"] else []
    if row["asked"]:
        return [*out, "decide_transfer"]
    if cause == "outside":
        return [*out, "check_place", "ask_citizen"]
    if rec and rec["primary"] and not rec["disagreement"]:
        out.append("confirm_recommended")
    elif not asked and len(row["guesses"]) > 1:
        out.append("ask_departments")
    if len(row["guesses"]) == 1 and not asked:
        out.append("confirm_guess")
    if not row["asked_citizen"]:
        out.append("ask_citizen")
    return out or ["decide"]


@router.get("/unidentified", dependencies=[Depends(require_supervisor)])
def unidentified(session: Session = Depends(get_session), domain: DomainConfig = Depends(get_domain)) -> list[dict]:
    """Complaints no department was found for, and transfers the supervisor has to decide about. Oldest first, emergencies before."""
    rows = session.exec(select(ReviewItem, Grievance).join(Grievance, Grievance.id == ReviewItem.grievance_id).where(
        Grievance.domain == domain.name, ReviewItem.state.in_(handover.WAITING), ReviewItem.kind.in_((*handover.UNPLACED, "transfer"))).order_by(ReviewItem.id)).all()
    out: dict[str, dict] = {}
    for item, g in rows:
        said, move = json.loads(item.payload_json or "{}"), handover.pending(session, g.id) if item.kind == "transfer" else None
        cat, dep = domain.rule(g.category_id, g.taluka), domain.departments.get(g.department_id or "")
        out[g.id] = {
            "grievance_id": g.id, "kind": "transfer" if item.kind == "transfer" else "unidentified", "reason": item.reason, "since": item.created_at, "status": g.status,
            "text": g.description_redacted, "english": g.english_text, "summary_en": g.summary_en, "language": g.language, "taluka": g.taluka, "locality": g.locality,
            "category_id": g.category_id, "category_name": f"{cat.category} / {cat.subcategory}" if cat else None, "priority": g.priority, "emergency": g.emergency,
            "confidential": handover.confidential(g), "submitted_at": g.submitted_at, "due_at": g.due_at,
            "department_id": g.officer_id, "department_name": dep.department_name if dep and g.officer_id else None,
            "guesses": said.get("ranking") or json.loads(g.ranking_json or "[]"), "label": "recommendation",
            "asked": {"department_id": move.to_department_id, "category_id": move.to_category_id, "reason": move.reason, "why": handover.WHY[move.why], "at": move.at} if move else None}
        row = out[g.id]
        row |= {"cause": said.get("cause"), "urgency": g.urgency, "confidence": g.intake_confidence if g.intake_confidence is not None else 0.0,
                "first_response": first_response.view(session, g.id), "processing": processing.view(session, g.id, True),
                "assessments": assessments.view(session, domain, g), "asked_citizen": citizen_questions.view(session, g.id, True)}
        row["next_steps"] = _next_steps(row["cause"], row)
    return same_problem.with_people(session, sorted(out.values(), key=lambda x: (not x["emergency"], _utc(x["since"]))))


def _utc(t: datetime) -> str:
    return t.isoformat()
