"""After a complaint: a government scheme that may fit, for the citizen who wrote it."""
import json
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, StrictBool, StrictInt, StrictStr
from sqlmodel import Session, select

from app.agents.logging import log_ai
from app.agents.nodes.intake import DraftOut
from app.api.deps import build_deps, get_domain, get_session
from app.api.intake import _own_draft
from app.core import schemes
from app.db.models import Draft, LedgerEntry
from app.domain.models import DomainConfig

router = APIRouter(prefix="/api/schemes", tags=["schemes"])
IST = timezone(timedelta(hours=5, minutes=30))


class SuggestIn(BaseModel):
    session_id: str = Field(min_length=1, max_length=100)
    draft_id: str = Field(min_length=1, max_length=100)


class CheckIn(SuggestIn):
    scheme_id: str = Field(min_length=1, max_length=60)
    answers: dict[str, StrictBool | StrictInt | StrictStr] = Field(max_length=20)


def _log(request: Request, session: Session, row: Draft, decision: str, scheme_id: str, summary: str) -> None:
    """Once per complaint and step. The answers and the outcome are personal, so the ledger does not have them (RULE-6)."""
    record, chosen = row.grievance_id or row.id, f"{summary}: {scheme_id}"
    old = session.exec(select(LedgerEntry.record_json).where(LedgerEntry.record_json.contains('"scheme_suggestion"'), LedgerEntry.record_json.contains(f'"{record}"'))).all()
    if any(r["record_id"] == record and r["decision"] == decision and r["reasoning_summary"] == chosen for r in map(json.loads, old)):
        return
    log_ai(build_deps(request, session), tool="scheme_suggestion", record_id=record, decision=decision, confidence=1.0, summary=chosen, policy_rule="RULE-7")
    session.commit()


@router.post("/suggest")
def suggest(body: SuggestIn, request: Request, session: Session = Depends(get_session), domain: DomainConfig = Depends(get_domain)) -> dict:
    row = _own_draft(session, body.draft_id, body.session_id)
    d = DraftOut(**json.loads(row.payload_json))
    if d.emergency:  # somebody in danger needs help, not a form
        return {"scheme": None}
    cat = domain.categories.get(d.category_suggestion.category_id) if d.category_suggestion else None
    s = schemes.pick(domain.name, cat.category_id if cat else None, f"{d.raw_text} {d.english_text}", sensitive=cat is None or cat.sensitive, today=datetime.now(IST).date())
    if s is None:
        return {"scheme": None}
    _log(request, session, row, "SCHEME_SUGGESTED", s.id, "fixed rules found a scheme that may fit")
    return {"scheme": schemes.show(s)}


@router.post("/check")
def check(body: CheckIn, request: Request, session: Session = Depends(get_session), domain: DomainConfig = Depends(get_domain)) -> dict:
    row = _own_draft(session, body.draft_id, body.session_id)
    s = schemes.load(domain.name).get(body.scheme_id)
    if s is None:
        raise HTTPException(404, "scheme not found")
    wrong = schemes.refused(s, body.answers)
    if wrong:
        raise HTTPException(422, {"code": "answers", "message": "some answers are not valid", "fields": wrong})
    _log(request, session, row, "SCHEME_CHECKED", s.id, "the citizen answered the questions of a scheme")
    return schemes.decide(s, body.answers)
