"""Intake agent: turns citizen text (mr/hi/en) into a structured draft and asks follow-ups.

The LLM only ever sees redacted text (RULE-6). Category and place must exist in the domain config;
anything else is treated as missing. If the LLM fails, the citizen can still submit with a
description and a taluka, and a human picks the category (RULE-12).
"""
import re
import uuid

from pydantic import BaseModel

from app.agents.i18n import t
from app.domain.models import DomainConfig
from app.llm.base import LLMError, LLMProvider
from app.llm.schemas import IntakeDraftLLM
from app.privacy.redact import redact

MIN_DESCRIPTION = 10


class CategorySuggestion(BaseModel):
    category_id: str
    label: str
    confidence: float
    label_kind: str = "recommendation"  # RULE-7


class Location(BaseModel):
    taluka: str | None = None
    locality: str | None = None


class DraftOut(BaseModel):
    draft_id: str
    language: str
    category_suggestion: CategorySuggestion | None
    description: str  # redacted, safe to show back and to send to the LLM
    raw_text: str  # citizen's own words, stored with the draft only
    location: Location
    urgency: str
    summary_en: str = ""
    english_text: str = ""  # redacted English rendering; used for similarity (translate-then-match)
    sentiment: str = "calm"
    missing_details: list[str]
    follow_up: str | None
    ready_to_confirm: bool
    shield: bool
    reply_text: str
    review_hint: str | None = None
    transcript: str | None = None
    reply_audio_b64: str | None = None


def _places(domain: DomainConfig) -> tuple[set[str], dict[str, str]]:
    talukas = {loc.taluka for loc in domain.localities}
    for dep in domain.departments.values():
        talukas |= set(dep.jurisdiction_talukas)
    locality_to_taluka = {loc.locality.lower(): loc.taluka for loc in domain.localities}
    return talukas, locality_to_taluka


def _match_place(text: str, domain: DomainConfig) -> Location:
    """Deterministic fallback: find a configured taluka/locality name in the text."""
    talukas, loc_map = _places(domain)
    lowered = text.lower()
    for loc, taluka in sorted(loc_map.items(), key=lambda kv: -len(kv[0])):
        if re.search(rf"(?<!\w){re.escape(loc)}(?!\w)", lowered):
            return Location(taluka=taluka, locality=next(l.locality for l in domain.localities if l.locality.lower() == loc))
    for taluka in sorted(talukas, key=len, reverse=True):
        if re.search(rf"(?<!\w){re.escape(taluka.lower())}(?!\w)", lowered):
            return Location(taluka=taluka)
    for taluka, aliases in domain.place_aliases.items():
        if taluka in talukas and any(re.search(rf"(?<!\w){re.escape(a)}(?!\w)", text) for a in aliases):
            return Location(taluka=taluka)
    return Location()


def _system_prompt(domain: DomainConfig) -> str:
    cats = "\n".join(f"{c.category_id}: {c.category} / {c.subcategory}" for c in domain.categories.values())
    talukas = ", ".join(sorted(_places(domain)[0]))
    return (
        "You turn a citizen's grievance into a structured draft. Text may be Marathi, Hindi or English and is "
        "already redacted (placeholders like [PHONE] are intentional). Choose category_id ONLY from this list, or "
        f"null if unsure:\n{cats}\nUse a taluka ONLY from: {talukas} (English spelling), or null. "
        "Give locality in English if mentioned. List missing_details the officer would need. "
        "Detect language (mr/hi/en). summary_en: one neutral English sentence. english_text: a faithful, complete English translation of the whole complaint in plain words (keep placeholders, add nothing). Never judge whether the complaint is "
        "valid, never reject it, never decide legal liability."
    )


def _english_text(llm_out, prev, redacted: str, lang: str) -> str:
    if llm_out and llm_out.english_text.strip():
        return redact(llm_out.english_text.strip()).text  # the model may echo something; redact again
    if lang == "en":
        return redacted
    return prev.english_text if prev else ""


def build_draft(text: str, language: str | None, domain: DomainConfig, llm: LLMProvider,
                session_draft: dict | None = None) -> DraftOut:
    prev = DraftOut(**session_draft) if session_draft else None
    raw = f"{prev.raw_text}\n{text}".strip() if prev else text.strip()
    redacted = redact(raw).text
    lang = language or (prev.language if prev else None)

    llm_out: IntakeDraftLLM | None = None
    review_hint = None
    try:
        llm_out = llm.structured(_system_prompt(domain), redacted, IntakeDraftLLM)
    except LLMError:
        review_hint = "llm_unavailable"

    lang = lang or (llm_out.language if llm_out else "en")
    talukas, loc_map = _places(domain)

    # Category: must exist in config; keep a previous valid answer if the new turn has none.
    suggestion = prev.category_suggestion if prev else None
    if llm_out and llm_out.category_id in domain.categories:
        cat = domain.categories[llm_out.category_id]
        suggestion = CategorySuggestion(category_id=cat.category_id, label=f"{cat.category} / {cat.subcategory}",
                                        confidence=llm_out.confidence)

    # Place: LLM answer if it is a configured place, else previous, else deterministic match.
    location = prev.location if prev else Location()
    if llm_out:
        loc = (llm_out.locality or "").strip()
        tal = (llm_out.taluka or "").strip()
        if loc.lower() in loc_map:
            location = Location(taluka=loc_map[loc.lower()], locality=loc)
        elif tal in talukas:
            location = Location(taluka=tal, locality=location.locality if location.taluka == tal else None)
    if not location.taluka:
        location = _match_place(raw, domain)

    missing = []
    if suggestion is None and review_hint is None:
        missing.append("category")
    if not location.taluka:
        missing.append("taluka")
    if len(raw) < MIN_DESCRIPTION:
        missing.append("description")

    follow_up = t(f"ask_{missing[0]}", lang) if missing else None
    ready = not missing
    if review_hint:
        reply = follow_up or t("llm_unavailable", lang)
    else:
        reply = follow_up or t("confirm_draft", lang)
    shield = bool(suggestion and (domain.categories[suggestion.category_id].sensitive
                                  or domain.categories[suggestion.category_id].identity_hiding))
    return DraftOut(
        draft_id=prev.draft_id if prev else uuid.uuid4().hex,
        language=lang,
        category_suggestion=suggestion,
        description=redacted,
        raw_text=raw,
        location=location,
        urgency=(llm_out.urgency if llm_out else (prev.urgency if prev else "medium")),
        summary_en=(llm_out.summary_en if llm_out else (prev.summary_en if prev else "")),
        english_text=_english_text(llm_out, prev, redacted, lang),
        sentiment=(llm_out.sentiment if llm_out else (prev.sentiment if prev else "calm")),
        missing_details=missing,
        follow_up=follow_up,
        ready_to_confirm=ready,
        shield=shield,
        reply_text=reply,
        review_hint=review_hint,
    )
