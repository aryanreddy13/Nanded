import base64
import json
import uuid
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, ValidationError
from sqlmodel import Session

from app.agents.i18n import t
from app.agents.nodes.intake import DraftOut, Location, build_draft
from app.api.deps import get_domain, get_llm, get_session, get_voice
from app.db.models import Draft
from app.domain.models import DomainConfig
from app.privacy.redact import redact
from app.voice.base import VoiceError
from app.voice.languages import normalize_lang

router = APIRouter(prefix="/api/intake", tags=["intake"])
MAX_DRAFT_CHARS = 2000  # whole draft, across all chat turns


class DraftIn(BaseModel):
    session_id: str = Field(min_length=1, max_length=100)
    text: str = Field(min_length=1, max_length=MAX_DRAFT_CHARS)
    language: Literal["mr", "hi", "en"] | None = None
    draft_id: str | None = None


def _stt_fallback(draft_id: str | None, lang: str) -> DraftOut:
    return DraftOut(
        draft_id=draft_id or str(uuid.uuid4()),
        language=lang,
        category_suggestion=None,
        description="",
        raw_text="",
        location=Location(),
        urgency="medium",
        missing_details=["description", "taluka", "category"],
        follow_up=t("stt_unavailable", lang),
        ready_to_confirm=False,
        shield=False,
        reply_text=t("stt_unavailable", lang),
        review_hint="stt_unavailable",
    )


async def _parse_request(request: Request, voice) -> tuple[DraftIn, bool, str | None, str | None]:
    """Parse JSON or multipart audio upload. Returns (DraftIn, is_voice, redacted_transcript, fallback_lang)."""
    ctype = (request.headers.get("content-type") or "").lower()
    if ctype.startswith("multipart/form-data"):
        form = await request.form()
        session_id = str(form.get("session_id") or "").strip()
        if not session_id:
            raise HTTPException(422, "session_id required")
        lang_raw = form.get("language")
        lang = normalize_lang(str(lang_raw)) if lang_raw else None
        draft_id = str(form.get("draft_id") or "").strip() or None
        audio_file = form.get("audio")
        if audio_file is not None and hasattr(audio_file, "read"):
            audio_bytes = await audio_file.read()
            try:
                tr = voice.stt.transcribe(audio_bytes, language=lang)
            except VoiceError:
                return DraftIn(session_id=session_id, text=" ", language=lang, draft_id=draft_id), True, None, lang or "en"
            clean_tr = redact(tr.text).text  # RULE-6: redact transcript immediately
            chosen_lang = lang or tr.language
            return DraftIn(session_id=session_id, text=clean_tr[:MAX_DRAFT_CHARS], language=chosen_lang, draft_id=draft_id), True, clean_tr, None
        text = str(form.get("text") or "").strip()
        if not text:
            raise HTTPException(422, "text or audio required")
        return DraftIn(session_id=session_id, text=text, language=lang, draft_id=draft_id), False, None, None

    try:
        payload = await request.json()
        return DraftIn(**payload), False, None, None
    except ValidationError as e:
        raise HTTPException(422, e.errors()) from e


@router.post("/draft", response_model=DraftOut, response_model_exclude={"raw_text"})
async def draft(
    request: Request,
    session: Session = Depends(get_session),
    domain: DomainConfig = Depends(get_domain),
    llm=Depends(get_llm),
    voice=Depends(get_voice),
) -> DraftOut:
    body, is_voice, redacted_tr, stt_fail_lang = await _parse_request(request, voice)
    if stt_fail_lang is not None:
        return _stt_fallback(body.draft_id, stt_fail_lang)

    prev = None
    if body.draft_id:
        row = session.get(Draft, body.draft_id)
        if row is None or row.session_id != body.session_id:
            raise HTTPException(404, "draft not found")
        if row.confirmed:
            raise HTTPException(409, "draft already submitted")
        prev = json.loads(row.payload_json)
        if len(prev.get("raw_text", "")) + 1 + len(body.text.strip()) > MAX_DRAFT_CHARS:
            lang = body.language or prev.get("language") or "en"
            raise HTTPException(422, {"code": "draft_too_long", "max_chars": MAX_DRAFT_CHARS,
                                      "message": t("draft_too_long", lang, max=MAX_DRAFT_CHARS)})

    out = build_draft(body.text, body.language, domain, llm, session_draft=prev)
    if is_voice:
        out.transcript = redacted_tr
        if not out.english_text and out.language != "en":
            try:
                translated = voice.translator.translate(out.description, out.language, "en")
                out.english_text = redact(translated).text  # RULE-6: redact translation too
            except VoiceError:
                pass
        try:
            mp3 = voice.tts.synthesize(out.reply_text, out.language)
            out.reply_audio_b64 = base64.b64encode(mp3).decode("ascii")
        except VoiceError:
            out.reply_audio_b64 = None

    row = session.get(Draft, out.draft_id) or Draft(id=out.draft_id, session_id=body.session_id)
    row.language = out.language
    row.payload_json = out.model_copy(update={"reply_audio_b64": None}).model_dump_json()
    session.add(row)
    session.commit()
    return out
