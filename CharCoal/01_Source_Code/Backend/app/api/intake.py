import json
import logging
import time
import uuid
from collections import OrderedDict
from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, Response, UploadFile
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field, StrictBool, StrictInt, StrictStr, model_validator, ValidationError
from sqlmodel import Session

from app.agents.i18n import t
from app.agents.logging import log_ai
from app.agents.nodes.intake import CategorySuggestion, DraftOut, Help, Location, build_draft, draft_in, with_answers, _cat_label
from app.agents.places import match_text, nearest_taluka
from app.agents.relanguage import citizen_words, labels, reply_texts
from app.api import emergency as emergency_api
from app.api.deps import build_deps, get_domain, get_llm, get_session, get_voice, maybe_citizen
from app.db.models import Draft
from app.core import citizen_photos, continue_match, same_problem
from app.core.models.evidence import MAX_BYTES
from app.domain.models import DomainConfig
from app.notify import emergency
from app.privacy.identity import hmac_identity, normalise_phone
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
    text: str = Field(default="", max_length=MAX_DRAFT_CHARS)  # empty: only the location is new
    language: Literal["mr", "hi", "en"] | None = None
    draft_id: str | None = None
    is_voice: bool = False
    # Where the phone is. Turned into a taluka at once; never stored or logged (RULE-6).
    lat: float | None = Field(default=None, ge=-90, le=90)
    lon: float | None = Field(default=None, ge=-180, le=180)
    accuracy_m: float | None = Field(default=None, ge=0, le=1_000_000)

    @model_validator(mode="after")
    def _something_new(self):
        if not self.text and not (self.draft_id and self.lat is not None and self.lon is not None):
            raise ValueError("text is required")
        return self


def _hidden(out: DraftOut) -> DraftOut:
    return out


PRIVATE = {"raw_text", "urgency", "replies", "translations"}  # kept with the draft, not sent to the citizen's page


def _draft_in(**fields) -> DraftIn:
    try:
        return DraftIn(**fields)
    except ValidationError as e:
        raise HTTPException(422, e.errors(include_context=False)) from e


def _own_draft(session: Session, draft_id: str, session_id: str) -> Draft:
    row = session.get(Draft, draft_id)
    if row is None or row.session_id != session_id:
        raise HTTPException(404, "draft not found")
    return row


def _stt_fallback(draft_id: str | None, lang: str, stt_ms: float = 0.0) -> DraftOut:
    return DraftOut(
        draft_id=draft_id or "",  # nothing is saved yet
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
        reply_ref="stt_unavailable",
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
        spot = {k: form.get(k) or None for k in ("lat", "lon", "accuracy_m")}
        audio_file = form.get("audio")
        if audio_file is not None and hasattr(audio_file, "read"):
            audio_bytes = await audio_file.read()
            t0 = time.perf_counter()
            try:
                tr = await run_in_threadpool(voice.stt.transcribe, audio_bytes, language=lang)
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
                _draft_in(session_id=session_id, text=clean_tr[:MAX_DRAFT_CHARS], language=chosen_lang, draft_id=draft_id, is_voice=True, **spot),
                True,
                clean_tr,
                None,
                stt_ms,
            )
        text = str(form.get("text") or "").strip()
        if not text:
            raise HTTPException(422, "text or audio required")
        is_voice = str(form.get("is_voice") or "").lower() == "true"
        return _draft_in(session_id=session_id, text=text, language=lang, draft_id=draft_id, is_voice=is_voice, **spot), is_voice, redact(text).text if is_voice else None, None, 0.0

    try:
        payload = await request.json()
        body = DraftIn(**payload)
        return body, body.is_voice, (redact(body.text).text if body.is_voice else None), None, 0.0
    except ValidationError as e:
        raise HTTPException(422, e.errors(include_context=False)) from e


@router.post("/draft", response_model=DraftOut, response_model_exclude=PRIVATE)
async def draft(
    request: Request,
    session: Session = Depends(get_session),
    domain: DomainConfig = Depends(get_domain),
    llm=Depends(get_llm),
    voice=Depends(get_voice),
) -> DraftOut:
    body, is_voice, redacted_tr, stt_fail_lang, stt_ms = await _parse_request(request, voice)
    # The AI takes a second or more: the others are answered meanwhile.
    return await run_in_threadpool(_read, request, session, domain, llm, body, is_voice, redacted_tr, stt_fail_lang, stt_ms)


def _read(request: Request, session: Session, domain: DomainConfig, llm, body: DraftIn, is_voice: bool, redacted_tr: str | None,
          stt_fail_lang: str | None, stt_ms: float) -> DraftOut:
    if stt_fail_lang is not None:
        log.info("voice_latency stt_ms=%.1f status=stt_unavailable", stt_ms)
        out = _stt_fallback(body.draft_id, stt_fail_lang, stt_ms)
        if body.draft_id:  # what was understood so far stays
            so_far = DraftOut(**json.loads(_own_draft(session, body.draft_id, body.session_id).payload_json))
            out = draft_in(so_far, stt_fail_lang, domain).model_copy(update={
                "reply_text": out.reply_text, "reply_ref": out.reply_ref, "review_hint": out.review_hint, "latency_ms": out.latency_ms})
        return out

    if not emergency.needs_help_now(body.text):  # help is never held up by a limit
        _not_too_many(request, body.session_id, body.language or "en")
    prev = None
    if body.draft_id:
        row = _own_draft(session, body.draft_id, body.session_id)
        if row.confirmed:
            raise HTTPException(409, "draft already submitted")
        prev = json.loads(row.payload_json)
        if len(prev.get("raw_text", "")) + 1 + len(body.text.strip()) > MAX_DRAFT_CHARS:
            lang = body.language or prev.get("language") or "en"
            raise HTTPException(422, {"code": "draft_too_long", "max_chars": MAX_DRAFT_CHARS,
                                      "message": t("draft_too_long", lang, max=MAX_DRAFT_CHARS)})

    t_llm = time.perf_counter()
    near = nearest_taluka(body.lat, body.lon, domain) if body.lat is not None and body.lon is not None else None

    def call_for_help(words: str, english: str = "") -> Help:
        return emergency_api.send(request, session, domain, body.session_id, emergency.Report(
            words=words, english=english, lat=body.lat, lon=body.lon, accuracy_m=body.accuracy_m, taluka=near), "danger to life reported")

    if not body.text and (near is None or prev["location"]["taluka"]):  # nothing to add to what is known
        return draft_in(DraftOut(**prev), prev["language"], domain).model_copy(update={"reply_text": "", "reply_ref": ""})
    before = emergency.already(session, body.session_id)
    helped = Help(state=before[0], sent_to=before[1], has_location=body.lat is not None) if before else None
    urgent = None
    if helped is None and emergency.needs_help_now(body.text):  # before the model, before any question
        helped = call_for_help(redact(body.text).text)
        urgent = helped.state
    elif helped is None and emergency.is_emergency(body.text):  # alerted as well, and the complaint is still sorted
        helped = call_for_help(redact(body.text).text)
    out = build_draft(body.text, body.language, domain, llm, session_draft=prev, near=near, urgent=urgent)
    if helped is None and emergency.is_emergency(out.english_text):
        helped = call_for_help(out.description, out.english_text)
        out.emergency, out.emergency_banner = True, t("emergency_banner", out.language)
    out.help = helped
    llm_ms = (time.perf_counter() - t_llm) * 1000.0

    t_db = time.perf_counter()
    row = session.get(Draft, out.draft_id) or Draft(id=out.draft_id, session_id=body.session_id)
    row.language = out.language
    row.payload_json = out.model_copy(update={"reply_audio_b64": None}).model_dump_json()
    if out.shield:
        row.area_cell = None
    elif body.lat is not None:
        row.area_cell = same_problem.cell(domain, body.lat, body.lon)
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


def _not_too_many(request: Request, session_id: str, lang: str) -> None:
    """A page or a caller that keeps asking the assistant is slowed down. Complaints themselves are never limited."""
    cfg, counts, now = request.app.state.domain.same_problem, request.app.state.draft_counts, time.monotonic()
    since = now - 60 * cfg.drafts_minutes
    if len(counts) > 5000:
        for k in [k for k, v in counts.items() if v[-1] < since]:
            del counts[k]
    seen = [x for x in counts.get(session_id, ()) if x > since]
    if len(seen) >= cfg.drafts_per_session:
        raise HTTPException(429, {"code": "slow_down", "message": t("slow_down", lang)})
    counts[session_id] = [*seen, now]


class SameIn(BaseModel):
    session_id: str = Field(min_length=1, max_length=100)
    draft_id: str = Field(min_length=1, max_length=100)
    phone: str | None = Field(default=None, max_length=20)
    language: Literal["mr", "hi", "en"] | None = None
    # Where the phone is, if it was not sent with the draft. Only the map cell is kept (RULE-6).
    lat: float | None = Field(default=None, ge=-90, le=90)
    lon: float | None = Field(default=None, ge=-180, le=180)
    answer: str | None = Field(default=None, max_length=2000)  # what a caller said when the case was read out


@router.post("/same")
def same(body: SameIn, request: Request, session: Session = Depends(get_session), domain: DomainConfig = Depends(get_domain)) -> dict:
    """Before sending: does this citizen have a case for this problem, or did others near them report it? No model is asked and
    nothing is decided; the citizen chooses. Without a match, or when this fails, the complaint is sent as usual."""
    row = _own_draft(session, body.draft_id, body.session_id)
    d = DraftOut(**json.loads(row.payload_json))
    if row.confirmed:
        raise HTTPException(409, "draft already submitted")
    if d.shield or d.category_suggestion is None:
        return {"match": None}
    if body.lat is not None and body.lon is not None:
        row.area_cell = same_problem.cell(domain, body.lat, body.lon)
        session.add(row)
        session.commit()
    phone = normalise_phone(body.phone or "")
    who = maybe_citizen(request) or (hmac_identity(phone, request.app.state.settings.hmac_secret) if len(phone) == 10 else None)
    lang = body.language or d.language
    found = same_problem.look(session, domain, who, d.category_suggestion.category_id, row.area_cell, d.location.taluka, d.location.locality, lang)
    return {"match": found, "emergency_banner": t("emergency_banner", lang) if d.emergency else None,
            **({"choice": "help" if emergency.needs_help_now(body.answer) else same_problem.spoken_choice(body.answer)} if body.answer else {})}


class AnswersIn(BaseModel):
    session_id: str = Field(min_length=1, max_length=100)
    draft_id: str = Field(min_length=1, max_length=100)
    language: Literal["mr", "hi", "en"]
    answers: dict[str, StrictBool | StrictInt | StrictStr] = Field(default={}, max_length=50)


@router.post("/answers", response_model=DraftOut, response_model_exclude=PRIVATE)
def answers(body: AnswersIn, session: Session = Depends(get_session), domain: DomainConfig = Depends(get_domain)) -> DraftOut:
    """Answers to the extra questions of the policy in force. Without answers: which questions are open now."""
    row = _own_draft(session, body.draft_id, body.session_id)
    if row.confirmed:
        raise HTTPException(409, "draft already submitted")
    out, refused = with_answers(DraftOut(**json.loads(row.payload_json)), body.answers, domain, body.language)
    if refused:
        raise HTTPException(422, {"code": "answers", "message": "some answers are not valid", "fields": refused})
    row.payload_json = out.model_dump_json()
    session.add(row)
    session.commit()
    return draft_in(out, body.language, domain)


class OpenDraft(BaseModel):
    draft_id: str = Field(min_length=1, max_length=100)
    session_id: str = Field(min_length=1, max_length=100)
    age_h: float = Field(ge=0)


class MatchIn(BaseModel):
    text: str = Field(max_length=MAX_DRAFT_CHARS)
    language: Literal["mr", "hi", "en"] | None = None
    hours_ago: float | None = Field(default=None, ge=0, le=48)
    drafts: list[OpenDraft] = Field(max_length=20)


class MatchOut(BaseModel):
    status: Literal["match", "several", "unclear", "none", "urgent", "unavailable"]
    draft_id: str | None = None
    language: str


@router.post("/match", response_model=MatchOut)
def match(body: MatchIn, request: Request, session: Session = Depends(get_session), domain: DomainConfig = Depends(get_domain),
          llm=Depends(get_llm)) -> MatchOut:
    """Which of these unfinished drafts the citizen's words mean. The words are not stored and no draft is changed.
    A draft counts only with the session it belongs to, and never when it is sensitive or already submitted."""
    lang = body.language or "en"
    if emergency.needs_help_now(body.text):
        return MatchOut(status="urgent", language=lang)
    if not body.text.strip():
        return MatchOut(status="unclear", language=lang)
    now = build_draft(body.text, body.language, domain, llm)
    lang = body.language or now.language
    if emergency.needs_help_now(now.english_text):
        return MatchOut(status="urgent", language=lang)
    model_away = now.review_hint in ("llm_unavailable", "rate_limit_busy")  # then only the citizen's own words are compared
    if now.shield:
        return MatchOut(status="none", language=lang)
    rows = [(d, session.get(Draft, d.draft_id)) for d in body.drafts]
    saved = [(d, DraftOut(**json.loads(row.payload_json))) for d, row in rows if row and row.session_id == d.session_id and not row.confirmed]
    saved = [(d, s) for d, s in saved if not s.shield]
    # only a place that was surely named may rule a complaint out
    taluka = match_text(body.text, domain, spelling=False).taluka or match_text(now.english_text, domain, spelling=False).taluka
    scores = [continue_match.score(now, taluka, body.text, s, domain) for _, s in saved]
    at = continue_match.choose(scores, [(s.location.taluka, s.location.locality) for _, s in saved], [d.age_h for d, _ in saved], body.hours_ago)
    if at is None:
        return MatchOut(status="unavailable" if model_away else "none" if continue_match.says_something(now, body.text) else "unclear", language=lang)
    if at < 0:
        return MatchOut(status="several", language=lang)
    found = saved[at][0].draft_id
    log_ai(build_deps(request, session), tool="continue_match", record_id=found, decision="UNFINISHED_DRAFT_FOUND",
           confidence=now.category_suggestion.confidence if now.category_suggestion else 0.5, policy_rule="RULE-7",
           summary=f"the caller's words fit 1 of {len(saved)} unfinished drafts of this caller (score {scores[at]}); the citizen confirms before it is registered")
    session.commit()
    return MatchOut(status="match", draft_id=found, language=lang)


class LanguageIn(BaseModel):
    session_id: str = Field(min_length=1, max_length=100)
    language: Literal["mr", "hi", "en"]
    draft_id: str | None = None
    refs: list[str] = Field(default=[], max_length=200)  # the assistant's sentences on the page, by reply_ref


class SaidAgain(BaseModel):
    text: str
    audio_url: str


class LanguageOut(BaseModel):
    draft: DraftOut | None = None
    replies: dict[str, SaidAgain]
    words: dict[str, str] = {}  # the citizen's own lines, translated for showing
    labels: dict[str, str]  # category and place ids


@router.post("/language", response_model=LanguageOut, response_model_exclude={"draft": PRIVATE})
def language(body: LanguageIn, session: Session = Depends(get_session), domain: DomainConfig = Depends(get_domain),
             llm=Depends(get_llm)) -> LanguageOut:
    """The whole conversation so far in another language. Changes nothing in the complaint."""
    lang, draft, words = body.language, None, {}
    if body.draft_id:
        row = _own_draft(session, body.draft_id, body.session_id)
        draft = DraftOut(**json.loads(row.payload_json))
        words = citizen_words(session, row, draft, lang, domain, llm)
    return LanguageOut(
        draft=draft_in(draft, lang, domain) if draft else None, words=words, labels=labels(domain, lang),
        replies={ref: SaidAgain(text=text, audio_url=f"/api/tts?text_id={_cache_tts(text, lang)}")
                 for ref, text in reply_texts(body.refs, draft, lang, domain).items()})


class PhotoOut(BaseModel):
    status: Literal["suggested", "matches", "unsure", "no_match", "skipped", "unavailable"]
    message: str
    suggestions: list[CategorySuggestion] = []
    label_kind: str = "recommendation"  # RULE-7


@router.post("/photo", response_model=PhotoOut)
def photo(request: Request, session_id: str = Form(min_length=1, max_length=100),
          language: Literal["mr", "hi", "en"] = Form("en"), draft_id: str | None = Form(None),
          lat: float | None = Form(None), lon: float | None = Form(None),
          accuracy_m: float | None = Form(None), captured_at: str | None = Form(None),
          photo: UploadFile = File(...), session: Session = Depends(get_session),
          domain: DomainConfig = Depends(get_domain)) -> PhotoOut:
    """Suggest a category from a citizen's photo. The model runs on this machine; the draft does not
    change until the citizen picks a suggestion. The photo is held for the officer until the complaint is sent."""
    if (lat is not None and not (-90 <= lat <= 90)) or (lon is not None and not (-180 <= lon <= 180)):
        raise HTTPException(422, "invalid photo coordinates")
    if accuracy_m is not None and accuracy_m < 0:
        raise HTTPException(422, "invalid accuracy_m")
    parsed_at: datetime | None = None
    if captured_at:
        try:
            parsed_at = datetime.fromisoformat(captured_at.replace("Z", "+00:00"))
            if parsed_at.tzinfo is None:
                parsed_at = parsed_at.replace(tzinfo=timezone.utc)
        except ValueError as e:
            raise HTTPException(422, "invalid captured_at timestamp") from e
    draft = None
    if draft_id:
        draft = DraftOut(**json.loads(_own_draft(session, draft_id, session_id).payload_json))
    vision = request.app.state.vision

    def answer(status: str, found: list[tuple[str, float]] = ()) -> PhotoOut:
        suggestions = [
            CategorySuggestion(category_id=c, label=_cat_label(domain.categories[c], domain, language), confidence=p)
            for c, p in found
        ]
        msg = (
            t(f"photo_{status}_named", language, detected=suggestions[0].label)
            if status in ("suggested", "matches") and suggestions
            else t(f"photo_{status}", language)
        )
        return PhotoOut(status=status, message=msg, suggestions=suggestions)

    data = photo.file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise HTTPException(413, t("photo_too_large", language))
    citizen_photos.keep(
        session, request.app.state.settings, session_id, data,
        lat=lat, lon=lon, accuracy_m=accuracy_m, captured_at=parsed_at,
        shield=bool(draft and draft.shield),
    )
    if draft and draft.shield:  # the officer looks at it, not the model
        return answer("skipped")
    if vision is None:
        return answer("unavailable")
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
