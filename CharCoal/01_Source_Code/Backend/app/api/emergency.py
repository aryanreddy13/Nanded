"""Help first: alert the ambulance and police, and add the name, number or location to an alert already sent."""
import json
from typing import Literal

from fastapi.concurrency import run_in_threadpool
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, ValidationError, field_validator
from sqlmodel import Session

from app.agents.logging import log_ai
from app.agents.nodes.intake import DraftOut, Help
from app.api.deps import build_deps, get_domain, get_session
from app.core import citizen_photos
from app.core.models.evidence import MAX_BYTES
from app.db.models import Draft
from app.domain.models import DomainConfig
from app.notify import emergency
from app.privacy.identity import normalise_phone

router = APIRouter(prefix="/api/emergency", tags=["emergency"])

SOS_TYPES = ("Fire", "Injury", "Attack", "Electric", "Other")


def send(request: Request, session: Session, domain: DomainConfig, session_id: str, report: emergency.Report, why: str) -> Help:
    state, sent_to = emergency.alert(session, request.app.state.mailer, domain, session_id, report)
    log_ai(build_deps(request, session), tool="emergency_alert", record_id=session_id, decision=f"ALERT_{state.upper()}", confidence=1.0,
           summary=f"{why}; alert reached: {', '.join(sent_to) or 'nobody'}; citizen shown 108/112", policy_rule="EMERGENCY_GUIDANCE")
    session.commit()
    return Help(state=state, sent_to=sent_to, has_location=report.lat is not None)


def _clean_name(v: str) -> str:
    return " ".join("".join(ch if ch.isprintable() else " " for ch in v).split())


def _clean_phone(v: str) -> str:
    if v.strip() and len(normalise_phone(v)) != 10:
        raise ValueError("phone must be a 10-digit Indian mobile number")
    return normalise_phone(v) if v.strip() else ""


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
        return _clean_name(v)

    @field_validator("phone")
    @classmethod
    def _phone(cls, v: str) -> str:
        return _clean_phone(v)


class SosIn(BaseModel):
    session_id: str = Field(min_length=1, max_length=100)
    language: Literal["mr", "hi", "en"] = "en"
    lat: float | None = Field(default=None, ge=-90, le=90)
    lon: float | None = Field(default=None, ge=-180, le=180)
    accuracy_m: float | None = Field(default=None, ge=0, le=1_000_000)


class SosUpdateIn(SosIn):
    alert_id: int | None = None
    sos_type: Literal["Fire", "Injury", "Attack", "Electric", "Other", ""] = ""
    name: str = Field(default="", max_length=80)
    phone: str = Field(default="", max_length=20)

    @field_validator("name")
    @classmethod
    def _one_line(cls, v: str) -> str:
        return _clean_name(v)

    @field_validator("phone")
    @classmethod
    def _phone(cls, v: str) -> str:
        return _clean_phone(v)


class SosCancelIn(BaseModel):
    session_id: str = Field(min_length=1, max_length=100)
    alert_id: int | None = None
    lat: float | None = Field(default=None, ge=-90, le=90)
    lon: float | None = Field(default=None, ge=-180, le=180)


class SosOut(Help):
    alert_id: int | None = None
    cancelled: bool = False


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


@router.post("/sos", response_model=SosOut)
def sos_send(body: SosIn, request: Request, session: Session = Depends(get_session), domain: DomainConfig = Depends(get_domain)) -> SosOut:
    """One-tap SOS without needing a complaint or draft_id."""
    state, sent_to, alert_id = emergency.alert_with_id(
        session, request.app.state.mailer, domain, body.session_id,
        emergency.Report(words="One-tap SOS emergency", english="One-tap SOS emergency",
                         lat=body.lat, lon=body.lon, accuracy_m=body.accuracy_m),
        kind="sos",
    )
    log_ai(build_deps(request, session), tool="emergency_sos", record_id=body.session_id,
           decision=f"SOS_{state.upper()}", confidence=1.0,
           summary=f"one-tap SOS; alert reached: {', '.join(sent_to) or 'nobody'}; citizen shown 108/112",
           policy_rule="EMERGENCY_GUIDANCE")
    session.commit()
    return SosOut(state=state, sent_to=sent_to, has_location=body.lat is not None, alert_id=alert_id, cancelled=False)


@router.post("/sos/update", response_model=SosOut)
async def sos_update(request: Request, session: Session = Depends(get_session), domain: DomainConfig = Depends(get_domain)) -> SosOut:
    """Optional post-SOS details (type, name, phone, live photo only if safe). Photo/GPS go only to the alert email (RULE-6)."""
    ctype = (request.headers.get("content-type") or "").lower()
    photo_jpeg: bytes | None = None
    if ctype.startswith("multipart/form-data"):
        form = await request.form()
        raw = {
            "session_id": str(form.get("session_id") or "").strip(),
            "language": str(form.get("language") or "en"),
            "alert_id": int(form["alert_id"]) if form.get("alert_id") else None,
            "sos_type": str(form.get("sos_type") or ""),
            "name": str(form.get("name") or ""),
            "phone": str(form.get("phone") or ""),
            **{k: float(form[k]) for k in ("lat", "lon", "accuracy_m") if form.get(k) not in (None, "")},
        }
        photo_file = form.get("photo")
        if photo_file is not None and hasattr(photo_file, "read"):
            blob = await photo_file.read(MAX_BYTES + 1)
            if len(blob) > MAX_BYTES:
                raise HTTPException(413, "photo too large")
            if blob:
                cleaned = citizen_photos.without_details(blob)
                if cleaned is None:
                    raise HTTPException(422, "unreadable photo")
                photo_jpeg = cleaned
    else:
        raw = await request.json()
    try:
        body = SosUpdateIn(**raw)
    except ValidationError as e:
        raise HTTPException(422, e.errors(include_context=False)) from e

    state, sent_to, alert_id = await run_in_threadpool(
        emergency.alert_with_id, session, request.app.state.mailer, domain, body.session_id,
        emergency.Report(
            words=f"One-tap SOS update ({body.sos_type})" if body.sos_type else "One-tap SOS details update",
            english=f"One-tap SOS update ({body.sos_type})" if body.sos_type else "One-tap SOS details update",
            lat=body.lat, lon=body.lon, accuracy_m=body.accuracy_m,
            name=body.name, phone=body.phone, sos_type=body.sos_type, photo_jpeg=photo_jpeg,
        ),
        kind="sos_update",
    )
    log_ai(build_deps(request, session), tool="emergency_sos_update", record_id=body.session_id,
           decision=f"SOS_UPDATE_{state.upper()}", confidence=1.0,
           summary=f"SOS follow-up details ({body.sos_type or 'unspecified'}); alert reached: {', '.join(sent_to) or 'nobody'}",
           policy_rule="EMERGENCY_GUIDANCE")
    session.commit()
    return SosOut(state=state, sent_to=sent_to, has_location=body.lat is not None, alert_id=alert_id or body.alert_id, cancelled=False)


@router.post("/sos/cancel", response_model=SosOut)
def sos_cancel(body: SosCancelIn, request: Request, session: Session = Depends(get_session), domain: DomainConfig = Depends(get_domain)) -> SosOut:
    """Sent by mistake: send a cancellation update, never blocked by rate limits, once per sent alert; keeps record."""
    status, sent_to, alert_id = emergency.cancel_alert(
        session, request.app.state.mailer, domain, body.session_id,
        alert_id=body.alert_id, lat=body.lat, lon=body.lon,
    )
    if status == "not_found":
        raise HTTPException(404, "sent SOS alert not found")
    if status == "already_cancelled":
        raise HTTPException(409, "SOS alert was already cancelled")
    log_ai(build_deps(request, session), tool="emergency_sos_cancel", record_id=body.session_id,
           decision=f"SOS_CANCEL_{status.upper()}", confidence=1.0,
           summary=f"citizen marked SOS sent by mistake; cancellation reached: {', '.join(sent_to) or 'nobody'}",
           policy_rule="EMERGENCY_GUIDANCE")
    session.commit()
    return SosOut(state=status, sent_to=sent_to, has_location=body.lat is not None, alert_id=alert_id, cancelled=(status == "cancelled"))
