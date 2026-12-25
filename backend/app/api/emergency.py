"""Help first: alert the ambulance and police, and add the name, number or location to an alert already sent."""
import json
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, field_validator
from sqlmodel import Session

from app.agents.logging import log_ai
from app.agents.nodes.intake import DraftOut, Help
from app.api.deps import build_deps, get_domain, get_session
from app.db.models import Draft
from app.domain.models import DomainConfig
from app.notify import emergency
from app.privacy.identity import normalise_phone

router = APIRouter(prefix="/api/emergency", tags=["emergency"])


def send(request: Request, session: Session, domain: DomainConfig, session_id: str, report: emergency.Report, why: str) -> Help:
    state, sent_to = emergency.alert(session, request.app.state.mailer, domain, session_id, report)
    log_ai(build_deps(request, session), tool="emergency_alert", record_id=session_id, decision=f"ALERT_{state.upper()}", confidence=1.0,
           summary=f"{why}; alert reached: {', '.join(sent_to) or 'nobody'}; citizen shown 108/112", policy_rule="EMERGENCY_GUIDANCE")
    session.commit()
    return Help(state=state, sent_to=sent_to, has_location=report.lat is not None)


class HelpIn(BaseModel):
    session_id: str = Field(min_length=1, max_length=100)
    draft_id: str = Field(min_length=1, max_length=100)
    language: Literal["mr", "hi", "en"] = "en"
    lat: float | None = Field(default=None, ge=-90, le=90)
    lon: float | None = Field(default=None, ge=-180, le=180)
    accuracy_m: float | None = Field(default=None, ge=0, le=1_000_000)
    name: str = Field(default="", max_length=80)
    phone: str = Field(default="", max_length=20)

    @field_validator("name")
    @classmethod
    def _one_line(cls, v: str) -> str:
        return " ".join("".join(ch if ch.isprintable() else " " for ch in v).split())

    @field_validator("phone")
    @classmethod
    def _phone(cls, v: str) -> str:
        if v.strip() and len(normalise_phone(v)) != 10:
            raise ValueError("phone must be a 10-digit Indian mobile number")
        return normalise_phone(v) if v.strip() else ""


@router.post("", response_model=Help)
def help_now(body: HelpIn, request: Request, session: Session = Depends(get_session), domain: DomainConfig = Depends(get_domain)) -> Help:
    """Sent by the page itself when it learns the location, or by the citizen's tap. Only for a draft that shows an emergency."""
    row = session.get(Draft, body.draft_id)
    if row is None or row.session_id != body.session_id:
        raise HTTPException(404, "draft not found")
    draft = DraftOut(**json.loads(row.payload_json))
    if not draft.emergency:
        raise HTTPException(409, "this draft does not describe an emergency")
    return send(request, session, domain, body.session_id, emergency.Report(
        words=draft.description, english=draft.english_text, lat=body.lat, lon=body.lon, accuracy_m=body.accuracy_m,
        taluka=draft.location.taluka, name=body.name, phone=body.phone), "details added to an emergency")
