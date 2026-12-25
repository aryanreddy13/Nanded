"""Simulated missed-call IVR callback intake and voice-note status updates."""
import base64
import json
import uuid
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, field_validator
from sqlmodel import Session

from app.agents.i18n import status_name, t
from app.agents.nodes.intake import DraftOut, build_draft
from app.api.deps import get_domain, get_llm, get_session, get_settings_dep, get_voice
from app.api.grievances import SubmitIn, submit as submit_grievance
from app.db.models import CallbackSession, Draft, Grievance
from app.domain.models import DomainConfig
from app.notify.channels import Notifier, OutgoingMessage
from app.privacy.identity import hmac_identity, normalise_phone
from app.privacy.redact import redact
from app.voice.base import VoiceError
from app.voice.languages import normalize_lang

router = APIRouter(prefix="/api/ivr", tags=["ivr"])
_CONFIRM_WORDS = {"1", "yes", "confirm", "true", "होय", "पुष्टी", "हाँ", "हां", "पुष्टि"}


class MissedCallIn(BaseModel):
    phone: str = Field(min_length=10, max_length=20)
    language: Literal["mr", "hi", "en"] = "mr"

    @field_validator("phone")
    @classmethod
    def _phone(cls, v: str) -> str:
        if len(normalise_phone(v)) != 10:
            raise ValueError("phone must be a 10-digit Indian mobile number")
        return v


def _tts_b64(voice, text: str, lang: str) -> str | None:
    try:
        return base64.b64encode(voice.tts.synthesize(text, lang)).decode("ascii")
    except VoiceError:
        return None


@router.post("/missed-call", status_code=201)
def missed_call(
    body: MissedCallIn,
    session: Session = Depends(get_session),
    settings=Depends(get_settings_dep),
    voice=Depends(get_voice),
) -> dict:
    citizen_hmac = hmac_identity(body.phone, settings.hmac_secret)  # RULE-6: never store raw phone
    sid = f"IVR-{uuid.uuid4().hex[:10]}"
    cb = CallbackSession(id=sid, citizen_hmac=citizen_hmac, language=body.language, state="queued")
    session.add(cb)
    prompt = t("ivr_welcome", body.language)
    Notifier.mock(session).send(
        OutgoingMessage(
            channel="ivr",
            recipient_ref=f"hmac:{citizen_hmac[:12]}",
            template="ivr_callback",
            body=prompt,
            grievance_id=sid,
            tier="Medium",
        )
    )
    session.commit()
    return {
        "session_id": sid,
        "status": "callback_queued",
        "language": body.language,
        "prompt": prompt,
        "prompt_audio_b64": _tts_b64(voice, prompt, body.language),
    }


@router.post("/callback/{session_id}/turn")
async def callback_turn(
    session_id: str,
    request: Request,
    session: Session = Depends(get_session),
    domain: DomainConfig = Depends(get_domain),
    llm=Depends(get_llm),
    settings=Depends(get_settings_dep),
    voice=Depends(get_voice),
) -> dict:
    cb = session.get(CallbackSession, session_id)
    if cb is None:
        raise HTTPException(404, "callback session not found")

    form = await request.form()
    lang_raw = form.get("language")
    lang = normalize_lang(str(lang_raw), default=cb.language) if lang_raw else cb.language
    confirm_flag = str(form.get("confirm") or "").strip().lower() in _CONFIRM_WORDS

    transcript_clean: str | None = None
    audio_file = form.get("audio")
    if audio_file is not None and hasattr(audio_file, "read"):
        audio_bytes = await audio_file.read()
        try:
            tr = voice.stt.transcribe(audio_bytes, language=lang)
            transcript_clean = redact(tr.text).text
            if not lang_raw:
                lang = tr.language
        except VoiceError:
            msg = t("stt_unavailable", lang)
            return {
                "session_id": sid if False else cb.id,
                "submitted": False,
                "ready_to_confirm": False,
                "reply_text": msg,
                "reply_audio_b64": _tts_b64(voice, msg, lang),
            }
    else:
        raw_text = str(form.get("text") or "").strip()
        if raw_text:
            transcript_clean = redact(raw_text).text

    if transcript_clean and transcript_clean.strip().lower() in _CONFIRM_WORDS and cb.draft_id:
        confirm_flag = True

    if confirm_flag:
        if not cb.draft_id:
            raise HTTPException(409, "no draft to confirm yet")
        res = submit_grievance(SubmitIn(draft_id=cb.draft_id, confirm=True), request, session, domain, settings)
        cb.grievance_id = res["grievance_id"]
        cb.state = "confirmed"
        session.add(cb)
        g = session.get(Grievance, cb.grievance_id)
        if g is not None and not g.identity_hiding and g.category_id is not None and g.citizen_hmac is None:
            g.citizen_hmac = cb.citizen_hmac
            session.add(g)
        notice = reply = t("submitted", lang, grievance_id=cb.grievance_id)
        if res.get("case_token"):
            reply += " " + t("case_token_note", lang, token=res["case_token"])
        Notifier.mock(session).send(
            OutgoingMessage(
                channel="ivr",
                recipient_ref=f"hmac:{cb.citizen_hmac[:12]}",
                template="ivr_confirmed",
                body=notice,  # never the case code: it is stored only as a hash
                grievance_id=cb.grievance_id,
                tier="Medium",
            )
        )
        session.commit()
        return {
            "session_id": cb.id,
            "submitted": True,
            "grievance_id": cb.grievance_id,
            "grievance_status": res["status"],
            "case_token": res.get("case_token"),
            "reply_text": reply,
            "reply_audio_b64": _tts_b64(voice, reply, lang),
        }

    if not transcript_clean:
        raise HTTPException(422, "audio, text, or confirm required")

    prev = None
    if cb.draft_id:
        prev_row = session.get(Draft, cb.draft_id)
        if prev_row:
            prev = json.loads(prev_row.payload_json)

    out: DraftOut = build_draft(transcript_clean, lang, domain, llm, session_draft=prev)
    row = session.get(Draft, out.draft_id) or Draft(id=out.draft_id, session_id=cb.id)
    row.language = out.language
    row.payload_json = out.model_copy(update={"reply_audio_b64": None}).model_dump_json()
    session.add(row)
    cb.draft_id = out.draft_id
    cb.language = out.language
    cb.state = "drafting"
    session.add(cb)
    session.commit()
    return {
        "session_id": cb.id,
        "submitted": False,
        "draft_id": out.draft_id,
        "language": out.language,
        "transcript": transcript_clean,
        "ready_to_confirm": out.ready_to_confirm,
        "missing_details": out.missing_details,
        "reply_text": out.reply_text,
        "reply_audio_b64": _tts_b64(voice, out.reply_text, out.language),
    }


@router.get("/callback/{session_id}/status")
def callback_status(
    session_id: str,
    session: Session = Depends(get_session),
    voice=Depends(get_voice),
) -> dict:
    cb = session.get(CallbackSession, session_id)
    if cb is None:
        raise HTTPException(404, "callback session not found")
    if not cb.grievance_id:
        raise HTTPException(409, "callback session has no submitted grievance yet")
    g = session.get(Grievance, cb.grievance_id)
    if g is None:
        raise HTTPException(404, "grievance not found")
    status_text = t("ivr_status", cb.language, grievance_id=g.id, status=status_name(g.status.value, cb.language))
    return {
        "session_id": cb.id,
        "grievance_id": g.id,
        "grievance_status": g.status.value,
        "language": cb.language,
        "status_text": status_text,
        "status_audio_b64": _tts_b64(voice, status_text, cb.language),
    }
