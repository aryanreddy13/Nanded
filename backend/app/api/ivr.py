"""Simulated missed-call IVR callback intake and voice-note status updates."""
import base64
import json
import uuid
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field, field_validator
from sqlmodel import Session

from app.agents.i18n import status_name, t
from app.agents.nodes.intake import DraftOut, Help, build_draft, choices_in, reply_in
from app.agents.relanguage import citizen_words, labels, reply_texts
from app.api import emergency as emergency_api
from app.api.deps import get_domain, get_llm, get_session, get_settings_dep, get_voice
from app.api.intake import _cache_tts
from app.api import same_problem as same_api
from app.api.grievances import SubmitIn, submit as submit_grievance
from app.core import same_problem
from app.db.models import CallbackSession, Draft, Grievance
from app.domain.models import DomainConfig
from app.notify.channels import Notifier, OutgoingMessage
from app.notify.graph import trigger_notify
from app.notify import emergency
from app.privacy.identity import hmac_identity, normalise_phone
from app.privacy.redact import redact
from app.voice.base import VoiceError
from app.voice.languages import normalize_lang

router = APIRouter(prefix="/api/ivr", tags=["ivr"])
_CONFIRM_WORDS = {"1", "yes", "confirm", "true", "होय", "पुष्टी", "हाँ", "हां", "पुष्टि"}


def _said_yes(value) -> bool:
    return str(value or "").strip().lower() in _CONFIRM_WORDS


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
    request: Request,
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
    trigger_notify(request, sid)
    return {
        "session_id": sid,
        "status": "callback_queued",
        "language": body.language,
        "prompt": prompt,
        "reply_ref": "welcome",
        "prompt_audio_b64": _tts_b64(voice, prompt, body.language),
    }


class LanguageIn(BaseModel):
    language: Literal["mr", "hi", "en"]
    refs: list[str] = Field(default=[], max_length=200)  # earlier messages of the call, by reply_ref


def _status_text(session: Session, cb: CallbackSession) -> tuple[Grievance, str]:
    g = session.get(Grievance, cb.grievance_id)
    if g is None:
        raise HTTPException(404, "grievance not found")
    return g, t("ivr_status", cb.language, grievance_id=g.id, status=status_name(g.status.value, cb.language))


def _match(session: Session, domain: DomainConfig, cb: CallbackSession, lang: str) -> dict | None:
    """A case that may be about the same problem. Danger to life and confidential complaints are never held up by it."""
    row = session.get(Draft, cb.draft_id)
    d = DraftOut(**json.loads(row.payload_json)) if row and not row.confirmed else None
    if d is None or d.shield or d.emergency or d.category_suggestion is None:
        return None
    return same_problem.look(session, domain, cb.citizen_hmac, d.category_suggestion.category_id, row.area_cell, d.location.taluka, d.location.locality, lang)


def _asked(voice, cb: CallbackSession, m: dict, lang: str) -> dict:
    said = f"{m['text']} {m['say']}"
    return {"session_id": cb.id, "submitted": False, "draft_id": cb.draft_id, "ready_to_confirm": False, "same": {"kind": m["kind"], "grievance_id": m["grievance_id"], "people": m["people"]},
            "reply_text": said, "reply_ref": "same", "reply_audio_b64": _tts_b64(voice, said, lang)}


def _chosen(request: Request, session: Session, domain: DomainConfig, voice, cb: CallbackSession, choice: str, words: str, lang: str) -> dict:
    """The caller said "same" or "I need help": their own words link them, nothing else does."""
    body = same_api.JoinIn(language=lang, draft_id=cb.draft_id, session_id=cb.id, text=words if emergency.needs_help_now(words) else "")
    body._who, sid = cb.citizen_hmac, cb.id
    out = (same_api.help_me if choice == "help" else same_api.join)(cb.same_id, body, request, Response(), session, domain)
    cb = session.get(CallbackSession, sid)
    cb.grievance_id, cb.state, cb.language = out["grievance_id"], "confirmed", lang
    session.add(cb)
    session.commit()
    return {"session_id": sid, "submitted": True, "grievance_id": out["grievance_id"], "grievance_status": out["status"], "case_token": None, "people": out.get("people"),
            "transcript": words, "emergency": choice == "help", "reply_text": out["text"], "reply_ref": "submitted", "reply_audio_b64": _tts_b64(voice, out["text"], lang)}


@router.post("/callback/{session_id}/language")
def callback_language(
    session_id: str,
    body: LanguageIn,
    session: Session = Depends(get_session),
    domain: DomainConfig = Depends(get_domain),
    llm=Depends(get_llm),
    voice=Depends(get_voice),
) -> dict:
    """Continue the call in another language: the current message is said again in it. Changes nothing in the case."""
    cb = session.get(CallbackSession, session_id)
    if cb is None:
        raise HTTPException(404, "callback session not found")
    cb.language = body.language
    draft = session.get(Draft, cb.draft_id) if cb.draft_id else None
    choices, words, current = {}, {}, None
    if draft:
        current = DraftOut(**json.loads(draft.payload_json))
        words = citizen_words(session, draft, current, body.language, domain, llm)
    if cb.grievance_id:
        prompt = _status_text(session, cb)[1]
    elif cb.state == "asked" and (m := _match(session, domain, cb, body.language)):
        prompt = f"{m['text']} {m['say']}"
    elif current:
        prompt, choices = reply_in(current, body.language, domain), choices_in(current, body.language, domain)
    else:
        prompt = t("ivr_welcome", body.language)
    said = reply_texts(body.refs, current, body.language, domain)
    if cb.grievance_id:
        said |= {"submitted": t("submitted", body.language, grievance_id=cb.grievance_id), "status": prompt}
    session.add(cb)
    session.commit()
    return {
        "session_id": session_id,
        "language": body.language,
        "replies": {ref: {"text": text, "audio_url": f"/api/tts?text_id={_cache_tts(text, body.language)}"} for ref, text in said.items()},
        "words": words,
        "labels": labels(domain, body.language),
        "prompt": prompt,
        "prompt_audio_b64": _tts_b64(voice, prompt, body.language),
        **choices,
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
    form = await request.form()
    audio_file = form.get("audio")
    audio = await audio_file.read() if audio_file is not None and hasattr(audio_file, "read") else None
    # Speech and the AI take a second or more: the others are answered meanwhile.
    return await run_in_threadpool(_turn, session_id, request, session, domain, llm, settings, voice, form, audio)


def _turn(session_id: str, request: Request, session: Session, domain: DomainConfig, llm, settings, voice, form, audio: bytes | None) -> dict:
    cb = session.get(CallbackSession, session_id)
    if cb is None:
        raise HTTPException(404, "callback session not found")
    lang_raw = form.get("language")
    lang = normalize_lang(str(lang_raw), default=cb.language) if lang_raw else cb.language
    confirm_flag = _said_yes(form.get("confirm"))

    transcript_clean: str | None = None
    if audio is not None:
        try:
            tr = voice.stt.transcribe(audio, language=lang)
            transcript_clean = redact(tr.text).text
            if not lang_raw:
                lang = tr.language
        except VoiceError:
            msg = t("stt_unavailable", lang)
            return {
                "session_id": cb.id,
                "submitted": False,
                "ready_to_confirm": False,
                "reply_text": msg,
                "reply_ref": "stt_unavailable",
                "reply_audio_b64": _tts_b64(voice, msg, lang),
            }
    else:
        raw_text = str(form.get("text") or "").strip()
        if raw_text:
            transcript_clean = redact(raw_text).text

    if cb.state == "asked":
        words = transcript_clean or ""
        choice = "help" if emergency.needs_help_now(words) else same_problem.spoken_choice(words)
        if choice in ("same", "help"):
            return _chosen(request, session, domain, voice, cb, choice, words, lang)
        m = _match(session, domain, cb, lang) if choice is None else None
        if m:
            return {**_asked(voice, cb, m, lang), "transcript": transcript_clean}
        cb.state, confirm_flag, transcript_clean = "apart", True, None  # another problem, or the case is gone: register what they said
    if transcript_clean and transcript_clean.strip().lower() in _CONFIRM_WORDS and cb.draft_id:
        row = session.get(Draft, cb.draft_id)
        # "yes" to "is it about potholes?" answers that question; it does not submit the complaint
        so_far = json.loads(row.payload_json) if row else {}
        confirm_flag = not (so_far.get("category_guess") or so_far.get("asking"))

    if confirm_flag:
        if not cb.draft_id:
            raise HTTPException(409, "no draft to confirm yet")
        if cb.state != "apart" and (m := _match(session, domain, cb, lang)):
            cb.state, cb.same_id, cb.language = "asked", m["grievance_id"], lang
            session.add(cb)
            session.commit()
            return _asked(voice, cb, m, lang)
        res = submit_grievance(SubmitIn(
            draft_id=cb.draft_id, confirm=True, different=cb.state == "apart", allow_unverified_location=_said_yes(form.get("not_listed"))), request, session, domain, settings)
        cb.grievance_id = res["grievance_id"]
        cb.state = "confirmed"
        cb.language = lang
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
        trigger_notify(request, cb.grievance_id)
        return {
            "session_id": cb.id,
            "submitted": True,
            "grievance_id": cb.grievance_id,
            "grievance_status": res["status"],
            "case_token": res.get("case_token"),
            "people": res.get("people"),
            "reply_text": reply,
            "reply_ref": "submitted",
            "reply_audio_b64": _tts_b64(voice, reply, lang),
        }

    if not transcript_clean:
        raise HTTPException(422, "audio, text, or confirm required")

    prev = None
    if cb.draft_id:
        prev_row = session.get(Draft, cb.draft_id)
        if prev_row:
            prev = json.loads(prev_row.payload_json)

    before = emergency.already(session, cb.id)
    helped = Help(state=before[0], sent_to=before[1]) if before else None
    urgent = None
    if helped is None and emergency.is_emergency(transcript_clean):
        # The caller's number is kept only as a hash; the page that holds the call adds it (POST /api/emergency).
        helped = emergency_api.send(request, session, domain, cb.id,
                                    emergency.Report(words=transcript_clean), "danger to life reported on a call")
        urgent = helped.state if emergency.needs_help_now(transcript_clean) else None
    out: DraftOut = build_draft(transcript_clean, lang, domain, llm, session_draft=prev, urgent=urgent)
    out.help = helped
    row = session.get(Draft, out.draft_id) or Draft(id=out.draft_id, session_id=cb.id)
    row.language = out.language
    row.payload_json = out.model_copy(update={"reply_audio_b64": None}).model_dump_json()
    session.add(row)
    cb.draft_id = out.draft_id
    # The caller's selected language wins over the detected one; the draft keeps the language it was spoken in.
    cb.language = reply_lang = lang if lang_raw else out.language
    reply = reply_in(out, reply_lang, domain)
    cb.state = "drafting"
    session.add(cb)
    session.commit()
    return {
        "session_id": cb.id,
        "submitted": False,
        "draft_id": out.draft_id,
        "language": reply_lang,
        "transcript": transcript_clean,
        "ready_to_confirm": out.ready_to_confirm,
        "missing_details": out.missing_details,
        **choices_in(out, reply_lang, domain),
        "emergency": out.emergency,
        "help": helped.model_dump() if helped else None,
        "reply_text": reply,
        "reply_ref": out.reply_ref,
        "reply_audio_b64": _tts_b64(voice, reply, reply_lang),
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
    g, status_text = _status_text(session, cb)
    return {
        "session_id": cb.id,
        "grievance_id": g.id,
        "grievance_status": g.status.value,
        "language": cb.language,
        "status_text": status_text,
        "reply_ref": "status",
        "status_audio_b64": _tts_b64(voice, status_text, cb.language),
    }
