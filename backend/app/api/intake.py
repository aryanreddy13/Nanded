import json
import logging
import time
import uuid
from collections import OrderedDict
from typing import Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, Response, UploadFile
from pydantic import BaseModel, Field, ValidationError
from sqlmodel import Session

from app.agents.i18n import t
from app.agents.logging import log_ai
from app.agents.nodes.intake import CategorySuggestion, DraftOut, Location, build_draft, _cat_label
from app.api.deps import build_deps, get_domain, get_llm, get_session, get_voice
from app.db.models import Draft
from app.core.models.evidence import MAX_BYTES
from app.domain.models import DomainConfig
from app.privacy.redact import redact
from app.vision.base import PhotoError, VisionError
from app.vision.categories import load_photo_categories, suggest
from app.voice.base import VoiceError
from app.voice.languages import normalize_lang

router = APIRouter(prefix="/api/intake", tags=["intake"])
tts_router = APIRouter(prefix="/api", tags=["voice"])
log = logging.getLogger("nyaya.voice")

MAX_DRAFT_CHARS = 2000  # whole draft, across all chat turns
_TTS_CACHE: OrderedDict[str, tuple[str, str]] = OrderedDict()
_TTS_CACHE_MAX = 256


def _cache_tts(text: str, lang: str) -> str:
    tid = uuid.uuid4().hex[:12]
    _TTS_CACHE[tid] = (redact(text).text, lang)
    while len(_TTS_CACHE) > _TTS_CACHE_MAX:
        _TTS_CACHE.popitem(last=False)
    return tid


class DraftIn(BaseModel):
    session_id: str = Field(min_length=1, max_length=100)
    text: str = Field(min_length=1, max_length=MAX_DRAFT_CHARS)
    language: Literal["mr", "hi", "en"] | None = None
    draft_id: str | None = None
    is_voice: bool = False


def _stt_fallback(draft_id: str | None, lang: str, stt_ms: float = 0.0) -> DraftOut:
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
        latency_ms={"stt": round(stt_ms, 1)},
    )


async def _parse_request(request: Request, voice) -> tuple[DraftIn, bool, str | None, str | None, float]:
    """Parse JSON or multipart audio upload. Returns (DraftIn, is_voice, redacted_transcript, fallback_lang, stt_ms)."""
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
            t0 = time.perf_counter()
            try:
                tr = voice.stt.transcribe(audio_bytes, language=lang)
            except VoiceError:
                return (
                    DraftIn(session_id=session_id, text=" ", language=lang, draft_id=draft_id, is_voice=True),
                    True,
                    None,
                    lang or "en",
                    (time.perf_counter() - t0) * 1000.0,
                )
            stt_ms = (time.perf_counter() - t0) * 1000.0
            clean_tr = redact(tr.text).text  # RULE-6: redact transcript immediately
            chosen_lang = lang or tr.language
            return (
                DraftIn(session_id=session_id, text=clean_tr[:MAX_DRAFT_CHARS], language=chosen_lang, draft_id=draft_id, is_voice=True),
                True,
                clean_tr,
                None,
                stt_ms,
            )
        text = str(form.get("text") or "").strip()
        if not text:
            raise HTTPException(422, "text or audio required")
        is_voice = str(form.get("is_voice") or "").lower() == "true"
        return DraftIn(session_id=session_id, text=text, language=lang, draft_id=draft_id, is_voice=is_voice), is_voice, redact(text).text if is_voice else None, None, 0.0

    try:
        payload = await request.json()
        body = DraftIn(**payload)
        return body, body.is_voice, (redact(body.text).text if body.is_voice else None), None, 0.0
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
    body, is_voice, redacted_tr, stt_fail_lang, stt_ms = await _parse_request(request, voice)
    if stt_fail_lang is not None:
        log.info("voice_latency stt_ms=%.1f status=stt_unavailable", stt_ms)
        return _stt_fallback(body.draft_id, stt_fail_lang, stt_ms)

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

    t_llm = time.perf_counter()
    out = build_draft(body.text, body.language, domain, llm, session_draft=prev)
    llm_ms = (time.perf_counter() - t_llm) * 1000.0

    t_db = time.perf_counter()
    row = session.get(Draft, out.draft_id) or Draft(id=out.draft_id, session_id=body.session_id)
    row.language = out.language
    row.payload_json = out.model_copy(update={"reply_audio_b64": None}).model_dump_json()
    session.add(row)
    session.commit()
    db_ms = (time.perf_counter() - t_db) * 1000.0

    usage = getattr(llm, "last_usage", {}) or {}
    out.latency_ms = {"stt": round(stt_ms, 1), "llm": round(llm_ms, 1), "db": round(db_ms, 1)}
    log.info(
        "intake_latency stt_ms=%.1f llm_ms=%.1f db_ms=%.1f tokens_in=%s tokens_out=%s retries=%s",
        stt_ms, llm_ms, db_ms,
        usage.get("prompt_tokens", 0), usage.get("completion_tokens", 0), usage.get("retries", 0),
    )

    if is_voice:
        out.transcript = redacted_tr
        tid = _cache_tts(out.reply_text, out.language)
        out.reply_audio_url = f"/api/tts?text_id={tid}"

    return out


class PhotoOut(BaseModel):
    status: Literal["suggested", "matches", "unsure", "no_match", "skipped", "unavailable"]
    message: str
    suggestions: list[CategorySuggestion] = []
    label_kind: str = "recommendation"  # RULE-7


@router.post("/photo", response_model=PhotoOut)
def photo(request: Request, session_id: str = Form(min_length=1, max_length=100),
          language: Literal["mr", "hi", "en"] = Form("en"), draft_id: str | None = Form(None),
          photo: UploadFile = File(...), session: Session = Depends(get_session),
          domain: DomainConfig = Depends(get_domain)) -> PhotoOut:
    """Suggest a category from a citizen's photo. The photo is read in memory and never stored or sent on; the
    draft does not change until the citizen picks a suggestion."""
    draft = None
    if draft_id:
        row = session.get(Draft, draft_id)
        if row is None or row.session_id != session_id:
            raise HTTPException(404, "draft not found")
        draft = DraftOut(**json.loads(row.payload_json))
    vision = request.app.state.vision

    def answer(status: str, found: list[tuple[str, float]] = ()) -> PhotoOut:
        return PhotoOut(status=status, message=t(f"photo_{status}", language), suggestions=[
            CategorySuggestion(category_id=c, label=_cat_label(domain.categories[c], domain, language), confidence=p)
            for c, p in found])

    if draft and draft.shield:
        return answer("skipped")
    if vision is None:
        return answer("unavailable")
    data = photo.file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise HTTPException(413, t("photo_too_large", language))
    try:
        reading = vision.read(data, domain.name)
    except PhotoError as e:
        raise HTTPException(422, t("photo_unreadable", language)) from e
    except VisionError as e:
        log.warning("photo check unavailable: %s", e)
        return answer("unavailable")
    found = suggest(reading, load_photo_categories(domain, request.app.state.settings.repo_root))
    current = draft.category_suggestion.category_id if draft and draft.category_suggestion else None
    best = found[0][1] if found else 0.0
    status = ("no_match" if not found else "unsure" if best < domain.min_confidence
              else "matches" if any(c == current and p == best for c, p in found) else "suggested")
    log_ai(build_deps(request, session), tool="photo_category", record_id=draft_id or "intake-photo",
           decision=f"PHOTO_{status.upper()}", confidence=best, model=vision.model, policy_rule="RULE-7",
           summary=f"photo suggests {', '.join(c for c, _ in found) or 'no category'}; the citizen decides")
    return answer(status, found)


@tts_router.get("/tts")
def synthesize_tts(text_id: str = Query(..., min_length=1), voice=Depends(get_voice)) -> Response:
    entry = _TTS_CACHE.get(text_id)
    if entry is None:
        raise HTTPException(404, "tts text_id not found or expired")
    text, lang = entry
    t0 = time.perf_counter()
    try:
        mp3 = voice.tts.synthesize(text, lang)
    except VoiceError as e:
        raise HTTPException(503, str(e)) from e
    tts_ms = (time.perf_counter() - t0) * 1000.0
    log.info("voice_latency tts_ms=%.1f bytes=%d", tts_ms, len(mp3))
    return Response(content=mp3, media_type="audio/mpeg")
