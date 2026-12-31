"""Sevak chat endpoint (typed chat only, mr/hi/en, length & rate limited)."""
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlmodel import Session

from app.agents.sevak import ALERT, MAX_MESSAGE_CHARS, MAX_TOKEN_CHARS, SevakThrottle, _session_ref, run_sevak_chat
from app.api import emergency as emergency_api
from app.api.deps import get_domain, get_llm, get_session, get_settings_dep
from app.domain.models import DomainConfig
from app.notify import emergency
from app.privacy.redact import redact

router = APIRouter(prefix="/api/sevak", tags=["sevak"])


class SevakChatIn(BaseModel):
    session_id: str = Field(min_length=1, max_length=100)
    message: str = Field(min_length=1, max_length=MAX_MESSAGE_CHARS)
    language: Literal["mr", "hi", "en"] = "en"
    grievance_id: str | None = Field(default=None, max_length=24)
    # Kept strictly separate from message so tokens never enter LLM context, logs, or chat history.
    case_token: str | None = Field(default=None, max_length=MAX_TOKEN_CHARS)


class SevakStatusHistoryItem(BaseModel):
    to: str
    status_label: str
    at: str


class SevakStatusCard(BaseModel):
    grievance_id: str
    status: str
    status_label: str
    category: str | None = None
    department: str | None = None
    taluka: str | None = None
    due_at: str
    rework_due_at: str | None = None
    sensitive: bool
    history: list[SevakStatusHistoryItem] = []


class SevakChatOut(BaseModel):
    reply: str
    language: Literal["mr", "hi", "en"]
    intent: str
    actions: list[str] = []
    carry_text: str | None = None
    grievance_id: str | None = None
    needs_token: bool = False
    token_invalid: bool = False
    status_restricted: bool = False
    emergency: bool = False
    fallback: bool = False
    status_card: SevakStatusCard | None = None
    demo_data: bool = True


@router.post("/chat", response_model=SevakChatOut)
def sevak_chat(
    body: SevakChatIn,
    request: Request,
    session: Session = Depends(get_session),
    domain: DomainConfig = Depends(get_domain),
    llm=Depends(get_llm),
    settings=Depends(get_settings_dep),
) -> dict:
    msg = body.message.strip()
    if not msg:
        raise HTTPException(422, "message is required")
    throttle = getattr(request.app.state, "sevak_throttle", None)
    if throttle is None:
        throttle = SevakThrottle()
        request.app.state.sevak_throttle = throttle
    urgent = emergency.is_emergency(msg)
    alert = ""
    if urgent:
        ref = _session_ref(body.session_id, settings.hmac_secret)  # the services hear of it first, without asking the citizen, once per conversation
        before = emergency.already(session, ref)
        state = before[0] if before and before[0] == "sent" else emergency_api.send(
            request, session, domain, ref, emergency.Report(words=redact(msg).text), "danger to life in the chat helper").state
        alert = ALERT["sent" if state == "sent" else "not_sent"][body.language]
    if not throttle.allow(body.session_id) and not urgent:  # help is never held up by a limit
        raise HTTPException(429, "Too many messages right now. Please wait a minute and try again.")
    out = run_sevak_chat(
        session=session,
        domain=domain,
        llm=llm,
        secret=settings.hmac_secret,
        session_id=body.session_id,
        message=msg,
        language=body.language,
        grievance_id=body.grievance_id,
        case_token=body.case_token,
    )
    return {**out, "reply": f"{out['reply']} {alert}"} if alert and out.get("emergency") else out
