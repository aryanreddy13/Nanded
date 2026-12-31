"""Intake agent: turns citizen text (mr/hi/en) into a structured draft and asks follow-ups.

The LLM only ever sees redacted text (RULE-6). Category and place must exist in the domain config;
anything else is treated as missing. If the LLM fails, the citizen can still submit with a
description and a taluka, and a human picks the category (RULE-12).
"""
import logging
import re
import uuid
from functools import lru_cache

import yaml
from pydantic import BaseModel

from app.agents.i18n import t
from app.agents.places import PlaceHit, home_talukas, is_outside, match_name, match_text, options, place_label, place_text
from app.config import REPO_ROOT
from app.domain.models import DomainConfig
from app.llm.base import LLMError, LLMProvider
from app.llm.schemas import IntakeDraftLLM
from app.privacy.redact import redact
from app.security.detector import PROMPT_GUARD_CLAUSE, detect_suspicious, wrap_untrusted
from app.rules import questions

logger = logging.getLogger(__name__)

MIN_DESCRIPTION = 10
MAX_ASK_PER_FIELD = 2

_MR_MARKERS = ("आहे", "नाही", "माझे", "तुमची", "येथे", "जवळ", "खड्डे", "पाणी", "रस्ता", "दुखत", "तक्रार", "तालुका", "आरोग्य", "सादर")
_HI_MARKERS = ("है", "नहीं", "मेरा", "आपकी", "यहाँ", "पास", "गड्ढे", "पानी", "सड़क", "दर्द", "समस्या", "शिकायत", "अस्पताल", "स्वास्थ्य")


class CategorySuggestion(BaseModel):
    category_id: str
    label: str
    confidence: float
    label_kind: str = "recommendation"  # RULE-7


class CategoryOption(BaseModel):
    category_id: str
    label: str


class Location(BaseModel):
    taluka: str | None = None
    locality: str | None = None


class TalukaOption(BaseModel):
    id: str
    label: str
    group: str = ""  # the district, for a grouped list
    also: str = ""  # older and other names, for the search box


class Reply(BaseModel):
    """One thing the assistant said, kept as its template so it can be said again in another language."""
    key: str
    category_id: str | None = None
    taluka: str | None = None
    emergency: bool = False  # it began with the emergency numbers
    field: str | None = None  # the policy's question it asks


class Help(BaseModel):
    """What came of an emergency alert. "off": alerts are not set up here."""
    state: str  # sent | failed | off
    sent_to: list[str] = []  # ambulance, police
    has_location: bool = False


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
    replies: list[Reply] = []
    reply_ref: str = ""  # which reply this is, for asking for it in another language
    translations: dict[str, dict[str, str]] = {}  # language -> the citizen's line -> its translation, for showing only
    review_hint: str | None = None
    transcript: str | None = None
    reply_audio_b64: str | None = None
    reply_audio_url: str | None = None
    latency_ms: dict[str, float] = {}
    asked_counts: dict[str, int] = {}
    taluka_options: list[TalukaOption] = []
    category_options: list[CategoryOption] = []
    out_of_jurisdiction: bool = False  # the named place is unknown
    outside_area: bool = False  # a known place, but none of this portal's officers cover it
    category_guess: CategoryOption | None = None  # an unsure guess, waiting for the citizen's yes or no
    other_guesses: list[str] = []
    rejected_categories: list[str] = []
    category_confirmed: bool = False  # the citizen said so: the model no longer changes it
    allow_unverified_location: bool = False
    detected_place: str | None = None
    place_from_device: bool = False  # worked out from the phone's location; the citizen checks it
    place_text: str = ""
    emergency: bool = False
    emergency_banner: str | None = None
    help: Help | None = None
    answers: dict = {}  # to the policy's extra questions, valid ones only
    questions: list[dict] = []  # still to answer, for a form (app/rules/questions.py)
    asking: str | None = None  # the one asked in words just now; the next message answers it
    skipped: list[str] = []  # could not be understood when spoken: asked again on the tracking page, never holding up the complaint


def detect_language(text: str, selected: str | None = None) -> str | None:
    """Detect mr vs hi when Devanagari is present; otherwise respect selected pill when given."""
    has_devanagari = any("\u0900" <= ch <= "\u097f" for ch in text)
    if has_devanagari:
        mr_hits = sum(1 for m in _MR_MARKERS if m in text)
        hi_hits = sum(1 for m in _HI_MARKERS if m in text)
        if mr_hits > hi_hits:
            return "mr"
        if hi_hits > mr_hits:
            return "hi"
        return selected if selected in ("mr", "hi") else "mr"
    return selected


def _taluka_options(domain: DomainConfig, lang: str, first: list[str] = ()) -> list[TalukaOption]:
    own = domain.area_name.get(lang) or domain.area_name.get("en") or ""
    return [TalukaOption(id=i, label=label, group=group or own, also=also) for i, label, group, also in options(domain, lang, first)]


def _model_place(tal: str, loc: str, raw: str, domain: DomainConfig) -> PlaceHit:
    """The place in the model's answer. A home locality is trusted unless the taluka named with it is elsewhere."""
    named = match_name(tal, domain, f"{loc} {raw}") if tal else PlaceHit()
    spot = match_name(loc, domain, f"{tal} {raw}") if loc else PlaceHit()
    if spot.taluka and spot.locality and not is_outside(domain, named.taluka):
        return spot
    if named.taluka:
        closer = spot.taluka and spot.taluka.lower() == loc.lower() and tal.lower() != named.taluka.lower()
        if closer and is_outside(domain, named.taluka):  # "Mumbai, Andheri": Andheri is the taluka
            return PlaceHit(taluka=spot.taluka)
        return PlaceHit(taluka=named.taluka, locality=loc or None)
    if named.choices:
        return named
    return PlaceHit(taluka=spot.taluka, locality=spot.locality or loc or None) if spot.taluka else spot


def _match_category_token(text: str, domain: DomainConfig) -> str | None:
    """Match an explicit category ID (e.g. from clicking a subcategory chip) in the citizen's message."""
    for cid in domain.categories:
        if re.search(rf"(?<!\w){re.escape(cid)}(?!\w)", text, flags=re.I):
            return cid
    return None


@lru_cache
def _intake_rules() -> dict:
    p = REPO_ROOT / "config" / "intake_rules.yaml"
    return yaml.safe_load(p.read_text(encoding="utf-8")) or {}


@lru_cache
def _catalog_i18n(domain_name: str) -> dict:
    p = REPO_ROOT / "config" / domain_name / "i18n_catalog.yaml"
    if not p.exists():
        return {}
    return yaml.safe_load(p.read_text(encoding="utf-8")) or {}


def _cat_label(cat, domain: DomainConfig, lang: str) -> str:
    if lang in ("mr", "hi"):
        entry = (_catalog_i18n(domain.name).get("categories") or {}).get(cat.category_id)
        if entry and entry.get(lang):
            return str(entry[lang])
        logger.warning(
            "Missing %s translation for category %s in domain %s; falling back to English",
            lang,
            cat.category_id,
            domain.name,
        )
    return f"{cat.category} / {cat.subcategory}"


MAX_FITS = 4  # more choices than this are no help to a citizen


def _fit(text: str, labels: list[str]) -> int:
    """How many different words of a category's names stand in the text, also when written as two ("street light")."""
    solid = re.sub(r"[\W_]+", "", text.lower())
    return max((len({w for w in re.findall(r"[^\W\d_]{4,}", label.lower()) if w.removesuffix("s") in solid}) for label in labels), default=0)


def _family_options(text: str, domain: DomainConfig, lang: str = "en") -> list[CategoryOption]:
    """The categories of every family in config/intake_rules.yaml that the text names a word of, best fit first (no hard-coded IDs)."""
    cfg = _intake_rules().get("category_families") or {}
    low = text.lower()
    named = [str(f.get("match") or "").lower() for f in cfg.values() if any(str(k).lower() in low for k in f.get("keywords") or [])]
    found = [c for c in domain.categories.values() if any(m and (m in c.category.lower() or m in c.subcategory.lower()) for m in named)]
    fit = lambda c: _fit(text, [f"{c.category} {c.subcategory}", *(_cat_label(c, domain, x) for x in ("mr", "hi"))])  # noqa: E731
    return [CategoryOption(category_id=c.category_id, label=_cat_label(c, domain, lang)) for c in sorted(found, key=lambda c: (-fit(c), c.category_id))]


def said(text: str, answer: str) -> bool:
    """True when the whole message is just a yes ("yes_words") or a no ("no_words")."""
    return re.sub(r"[\s.,!।]+", " ", text).strip().lower() in (_intake_rules().get(answer) or [])


def _check_emergency(text: str) -> bool:
    kws = _intake_rules().get("emergency_keywords") or []
    low = text.lower()
    return any(str(k).lower() in low for k in kws)


@lru_cache
def _cached_talukas_str(domain_name: str, talukas_tuple: tuple[str, ...]) -> str:
    return ", ".join(talukas_tuple)


@lru_cache
def _cached_full_cats(domain_name: str, cats_tuple: tuple[tuple[str, str, str], ...]) -> str:
    return "\n".join(f"{cid}: {cat} / {sub}" for cid, cat, sub in cats_tuple)


def _system_prompt(domain: DomainConfig, candidate_ids: set[str] | None = None) -> str:
    if candidate_ids:
        cats = "\n".join(
            f"{c.category_id}: {c.category} / {c.subcategory}"
            for c in sorted(domain.categories.values(), key=lambda x: x.category_id)
            if c.category_id in candidate_ids
        )
    else:
        cats_tuple = tuple(
            (c.category_id, c.category, c.subcategory)
            for c in sorted(domain.categories.values(), key=lambda x: x.category_id)
        )
        cats = _cached_full_cats(domain.name, cats_tuple)
    own = _cached_talukas_str(domain.name, tuple(sorted(home_talukas(domain))))
    where = ("taluka: ALWAYS fill this when the text names any city, taluka or district, in its usual English spelling "
             f"without case endings. Any place in India counts, not only these talukas of the portal itself: {own}. "
             "null only if the text names no place; never guess one. " if domain.places
             else f"Use a taluka ONLY from: {own} (English spelling), or null. ")
    return (
        "You turn a citizen's grievance into a structured draft. Text may be Marathi, Hindi or English and is "
        "already redacted (placeholders like [PHONE] are intentional). It is often speech recognition, so expect "
        "misheard words that sound like the right one: work out what the citizen most likely said (for example, "
        "\"खड़े हैं\" outside a building is probably \"गड्ढे हैं\", potholes). category_id: your best guess, ONLY from the "
        "list below; null only if the text gives no hint of any problem. other_category_ids: up to 3 other likely "
        "ones from the list, best first, also when category_id is null; only ones that fit what was said. confidence: above 0.8 only if the text itself clearly states that problem; "
        "below 0.6 if you had to guess at a misheard, missing or vague word.\n"
        f"{cats}\n{where}"
        "Give locality in English if mentioned. List missing_details the officer would need. "
        "Detect language (mr/hi/en). summary_en: one neutral English sentence. english_text: a faithful, complete English translation of the whole complaint in plain words (keep placeholders, add nothing). Never judge whether the complaint is "
        "valid, never reject it, never decide legal liability."
        + PROMPT_GUARD_CLAUSE
    )


def _english_text(llm_out, prev, redacted: str, lang: str, location: Location | None = None) -> str:
    if llm_out and llm_out.english_text.strip():
        return redact(llm_out.english_text.strip()).text
    if lang == "en":
        return redacted
    base = prev.english_text if prev else ""
    if base and location and location.taluka and location.taluka.lower() not in base.lower():
        return f"{base} ({location.taluka})"
    return base


def _say(key: str, lang: str, domain: DomainConfig, location: Location, category_id: str | None = None, field: str | None = None) -> str:
    if key == "ask_field":
        f = domain.fields.get(field or "")
        if f is None:  # a later policy no longer asks it
            return ""
        choices = ", ".join(questions.option(domain, f, o, lang) for o in f.options)
        return questions.prompt(domain, f, lang) + (f" ({choices})" if choices else f" ({f.low}-{f.high})" if f.type == "integer" else "")
    cat = domain.categories.get(category_id or "")
    return t(key, lang, category=_cat_label(cat, domain, lang) if cat else "", area=domain.area_name.get(lang) or domain.name.title(),
             taluka=place_label(location.taluka, domain, lang) if location.taluka else "")


def reply_in(draft: DraftOut, lang: str, domain: DomainConfig) -> str:
    """The draft's current question or read-back, in `lang`."""
    return say_again(draft.replies[-1], lang, domain) if draft.replies else draft.reply_text


def say_again(r: Reply, lang: str, domain: DomainConfig) -> str:
    text = _say(r.key, lang, domain, Location(taluka=r.taluka), r.category_id, r.field)
    return f"{t('emergency_banner', lang)} {text}" if r.emergency else text


def draft_in(draft: DraftOut, lang: str, domain: DomainConfig) -> DraftOut:
    """Everything the draft shows, in `lang`. For showing only: the case keeps the language it was reported in."""
    choices = choices_in(draft, lang, domain)
    about = domain.categories.get(draft.category_suggestion.category_id) if draft.category_suggestion else None
    reply = reply_in(draft, lang, domain)
    return DraftOut(**{
        **draft.model_dump(), **choices, "language": lang, "reply_text": reply,
        "follow_up": reply if draft.follow_up else None,
        "category_suggestion": draft.category_suggestion.model_copy(update={"label": _cat_label(about, domain, lang)}).model_dump() if about else None,
        "emergency_banner": t("emergency_banner", lang) if draft.emergency else None,
        "place_text": place_text(draft.location.taluka, draft.location.locality, domain, lang),
    })


def choices_in(draft: DraftOut, lang: str, domain: DomainConfig) -> dict:
    """What the current question asks the citizen to choose from, in `lang`."""
    first = [o.id for o in draft.taluka_options]
    guess = domain.categories.get(draft.category_guess.category_id) if draft.category_guess else None
    return {
        "category_guess": {"category_id": guess.category_id, "label": _cat_label(guess, domain, lang)} if guess else None,
        "taluka_options": [o.model_dump() for o in _taluka_options(domain, lang, first)] if first else [],
        "category_options": [{"category_id": o.category_id, "label": _cat_label(domain.categories[o.category_id], domain, lang)}
                             for o in draft.category_options if o.category_id in domain.categories],
        "allow_unverified_location": draft.allow_unverified_location,
    }


def build_draft(text: str, language: str | None, domain: DomainConfig, llm: LLMProvider,
                session_draft: dict | None = None, near: str | None = None, urgent: str | None = None) -> DraftOut:
    """`near` is the taluka the citizen's phone is in. It is used only while the citizen has named no place.
    `urgent` is the outcome of an emergency alert sent just now: help comes first, so nothing is asked."""
    prev = DraftOut(**session_draft) if session_draft else None
    guessed = prev.category_guess if prev else None
    about_before = (prev.category_guess or prev.category_suggestion) if prev else None
    wrong = said(text, "wrong_category_words")
    answers, asked = dict(prev.answers) if prev else {}, dict(prev.asked_counts) if prev else {}
    skipped = list(prev.skipped) if prev else []
    asking = domain.fields.get(prev.asking or "") if prev and urgent is None and not wrong else None
    if text.strip().upper() in domain.categories or not text.strip():
        asking = None
    if asking:  # the message answers the policy's question; it is not part of the complaint
        value = questions.heard(domain, asking, text, lambda x: said(x, "yes_words"), lambda x: said(x, "no_words"))
        if value is not None:
            answers[asking.field_id] = value
        else:
            asked[asking.field_id] = asked.get(asking.field_id, 0) + 1
            if asked[asking.field_id] >= MAX_ASK_PER_FIELD:
                skipped.append(asking.field_id)
    said_yes = bool(guessed and not asking and said(text, "yes_words"))
    said_no = bool(about_before and not asking and (wrong or said(text, "no_words")))
    only_answer = bool(asking) or said_yes or said_no or text.strip().upper() in domain.categories  # not part of the complaint
    raw = (prev.raw_text if only_answer else f"{prev.raw_text}\n{text}".strip()) if prev else "" if only_answer else text.strip()
    redacted = redact(raw).text
    detected = detect_language(text, language)
    lang = detected or (prev.language if prev else None)

    explicit_cid = None if asking else guessed.category_id if said_yes else _match_category_token(text, domain)
    confirmed = bool(explicit_cid or (prev and prev.category_confirmed and not said_no))
    rejected = [*prev.rejected_categories, *([about_before.category_id] if said_no else [])] if prev else []
    other_guesses = list(prev.other_guesses) if prev else []
    pre_place = PlaceHit() if asking else match_text(text, domain)
    prev_cat = prev.category_suggestion if prev else None
    if prev and prev.place_from_device:
        near = near or prev.location.taluka
    prev_loc = prev.location if prev and not prev.place_from_device else Location()
    fam_candidates = _family_options(raw, domain, "en")
    candidate_ids = {o.category_id for o in fam_candidates} if fam_candidates else None

    # Fast path: skip LLM when category & taluka are already resolved deterministically
    skip_llm = (
        only_answer or not text.strip() or urgent is not None
        or (explicit_cid is not None and (pre_place.taluka is not None or prev_loc.taluka is not None))
        or (prev_cat is not None and pre_place.taluka is not None and len(raw) >= MIN_DESCRIPTION)
    )

    llm_input = wrap_untrusted("CITIZEN_COMPLAINT", redacted)
    if prev:
        ctx_parts = [
            f"category={prev.category_suggestion.category_id if prev.category_suggestion else 'none'}",
            f"taluka={prev_loc.taluka or 'none'}",
        ]
        if prev.english_text:
            ctx_parts.append(f"english_so_far={prev.english_text}")
        llm_input = f"[Draft context: {', '.join(ctx_parts)}]\n{llm_input}"

    llm_out: IntakeDraftLLM | None = None
    review_hint = None
    if not skip_llm:
        try:
            llm_out = llm.structured(_system_prompt(domain, candidate_ids), llm_input, IntakeDraftLLM, timeout_s=8.0)
        except LLMError as e:
            review_hint = "rate_limit_busy" if "rate_limit_busy" in str(e) else "llm_unavailable"

    lang = lang or (llm_out.language if llm_out else "en")

    # Category: the citizen's own choice -> confident LLM answer -> previous. An unsure answer is only a guess that
    # the citizen is asked to confirm.
    suggestion = prev.category_suggestion if prev and not said_no else None
    guess = None if said_no or explicit_cid else guessed
    if llm_out:
        other_guesses = [c for c in dict.fromkeys(llm_out.other_category_ids)
                         if c in domain.categories and c != llm_out.category_id][:3] or other_guesses
    if explicit_cid:
        cat = domain.categories[explicit_cid]
        suggestion = CategorySuggestion(category_id=cat.category_id, label=_cat_label(cat, domain, lang),
                                        confidence=0.95)
    elif llm_out and not confirmed and llm_out.category_id in domain.categories and llm_out.category_id not in rejected:
        cat = domain.categories[llm_out.category_id]
        if llm_out.confidence < domain.min_confidence:
            if suggestion is None:
                guess = CategoryOption(category_id=cat.category_id, label=_cat_label(cat, domain, lang))
        else:
            guess = None
            suggestion = CategorySuggestion(category_id=cat.category_id, label=_cat_label(cat, domain, lang),
                                            confidence=llm_out.confidence)

    # Place: picked or named in this turn -> LLM answer -> previous -> deterministic match on the whole text.
    location = prev_loc
    out_of_jurisdiction = bool(prev and prev.out_of_jurisdiction)
    detected_place = prev.detected_place if prev else None
    hit = PlaceHit()
    if skip_llm and pre_place.taluka:
        hit = pre_place
    elif llm_out:
        tal, loc = (llm_out.taluka or "").strip(), (llm_out.locality or "").strip()
        hit = _model_place(tal, loc, raw, domain)
        if not hit.taluka and (tal or loc) and not hit.choices:
            out_of_jurisdiction, detected_place = True, tal or loc
    if hit.taluka == location.taluka and not hit.locality:
        hit.locality = location.locality
    if not hit.taluka and not location.taluka:
        named = pre_place if pre_place.taluka else match_text(raw, domain)
        hit = named if named.taluka or not hit.choices else hit
    if hit.taluka:
        location = Location(taluka=hit.taluka, locality=hit.locality)
        out_of_jurisdiction = False
    elif hit.choices:
        out_of_jurisdiction = False
    from_device = bool(near and not location.taluka and not out_of_jurisdiction and (not hit.choices or near in hit.choices))
    if from_device:
        location = Location(taluka=near)

    eng = _english_text(llm_out, prev, redacted, lang, location)
    emergency = bool(urgent or (prev and prev.emergency) or _check_emergency(f"{raw} {eng}"))

    missing = []
    if suggestion is None and review_hint is None and urgent is None:
        missing.append("category")
    if not location.taluka:
        missing.append("taluka")
    if len(raw) < MIN_DESCRIPTION and asked.get("description", 0) < MAX_ASK_PER_FIELD:
        missing.append("description")

    follow_up_key: str | None = None
    taluka_options: list[TalukaOption] = []
    category_options: list[CategoryOption] = []
    allow_unverified = False
    settled_by_officer: str | None = None  # the category stays open: an officer chooses it, and nothing blocks the citizen

    if missing and missing[0] == "category":
        tries = asked.get("category", 0) + 1
        likely = [c for c in other_guesses if c not in rejected]
        fits = [o for o in _family_options(raw, domain, lang) if o.category_id not in rejected] if not likely else [
            CategoryOption(category_id=c, label=_cat_label(domain.categories[c], domain, lang)) for c in likely]
        if not guess and (rejected or emergency or likely or tries >= MAX_ASK_PER_FIELD):
            missing.remove("category")
            asked["category"] = min(MAX_ASK_PER_FIELD, tries)
            category_options = fits[:MAX_FITS]
            settled_by_officer = "choose_subcategory" if fits else "emergency_record" if emergency else "officer_chooses"

    if missing:
        first_missing = missing[0]
        asked[first_missing] = min(MAX_ASK_PER_FIELD, asked.get(first_missing, 0) + 1)
        if first_missing == "category":
            fam_opts = [o for o in _family_options(raw, domain, lang) if o.category_id not in rejected]
            if guess:
                follow_up_key = "confirm_category"
            elif fam_opts:
                category_options = fam_opts[:MAX_FITS]
                follow_up_key = "choose_subcategory"
            else:
                follow_up_key = "ask_problem"
        elif first_missing == "taluka":
            taluka_options = _taluka_options(domain, lang, hit.choices)
            allow_unverified = bool(domain.coordination_department_id) and (out_of_jurisdiction or asked["taluka"] >= MAX_ASK_PER_FIELD)
            follow_up_key = ("choose_same_name" if hit.choices else "out_of_jurisdiction" if out_of_jurisdiction
                             else "choose_taluka_or_unverified" if allow_unverified else "ask_taluka_noted" if suggestion else "ask_taluka")
        else:
            follow_up_key = f"ask_{first_missing}"
    if from_device:
        taluka_options = _taluka_options(domain, lang, [near])

    # The policy's own questions come last, and never hold up an emergency.
    rule = domain.rule(suggestion.category_id, location.taluka) if suggestion else None
    left = questions.to_ask(domain, rule, answers)
    pending = [] if urgent is not None or emergency else [f for f in left if f not in skipped]
    ask_now = pending[0] if pending and not missing else None
    if ask_now:
        follow_up_key = "ask_field"
    ready = not missing and not pending
    outside = is_outside(domain, location.taluka)
    about = guess or suggestion
    about_id = about.category_id if about else None
    if review_hint:
        reply_key = follow_up_key or ("rate_limit_busy" if review_hint == "rate_limit_busy" else "llm_unavailable")
    else:
        if settled_by_officer and (category_options or not follow_up_key):
            follow_up_key = settled_by_officer
        if urgent:
            follow_up_key, allow_unverified = "help_sent" if urgent == "sent" else "emergency_record", bool(domain.coordination_department_id) and not location.taluka
        reply_key = follow_up_key or ("confirm_outside" if outside else "confirm_located" if from_device else "confirm_draft")
    said_now = Reply(key=reply_key, category_id=about_id, taluka=location.taluka, emergency=emergency and not (prev and prev.emergency), field=ask_now)
    replies = [*(prev.replies if prev else []), said_now]
    reply = say_again(said_now, lang, domain)

    shield = bool(about_id and (domain.categories[about_id].sensitive or domain.categories[about_id].identity_hiding))
    return DraftOut(
        draft_id=prev.draft_id if prev else uuid.uuid4().hex,
        language=lang,
        category_suggestion=suggestion,
        description=redacted,
        raw_text=raw,
        location=location,
        urgency=(llm_out.urgency if llm_out else (prev.urgency if prev else "medium")),
        summary_en=(llm_out.summary_en if llm_out else (prev.summary_en if prev else "")),
        english_text=eng,
        sentiment=(llm_out.sentiment if llm_out else (prev.sentiment if prev else "calm")),
        missing_details=[*missing, *pending],
        answers=answers,
        questions=questions.show(domain, pending),
        asking=ask_now,
        skipped=skipped,
        follow_up=reply if follow_up_key else None,
        ready_to_confirm=ready,
        shield=shield,
        reply_text=reply,
        replies=replies,
        reply_ref=f"reply:{len(replies) - 1}",
        translations=prev.translations if prev else {},
        review_hint=review_hint,
        asked_counts=asked,
        taluka_options=taluka_options,
        category_options=category_options,
        category_guess=guess if not suggestion else None,
        other_guesses=other_guesses,
        rejected_categories=rejected,
        category_confirmed=confirmed,
        out_of_jurisdiction=out_of_jurisdiction,
        outside_area=outside,
        allow_unverified_location=allow_unverified,
        detected_place=detected_place,
        place_from_device=from_device,
        place_text=place_text(location.taluka, location.locality, domain, lang),
        emergency=emergency,
        emergency_banner=t("emergency_banner", lang) if emergency else None,
    )


def with_answers(draft: DraftOut, given: dict, domain: DomainConfig, lang: str) -> tuple[DraftOut, list[str]]:
    """The draft with answers from the form, under the rules in force now, and the fields whose answer is not valid.
    Nothing else about the complaint is asked or changed."""
    answers, refused = dict(draft.answers), []
    for name, value in given.items():
        f = domain.fields.get(name)
        got = questions.clean(f, value) if f else None
        if got is None:
            refused.append(name)
        else:
            answers[name] = got
    rule = domain.rule(draft.category_suggestion.category_id, draft.location.taluka) if draft.category_suggestion else None
    left = questions.to_ask(domain, rule, answers)
    pending = [] if draft.emergency or draft.help else [f for f in left if f not in draft.skipped]
    other = [m for m in draft.missing_details if m in ("category", "taluka", "description")]
    ask_now = pending[0] if pending and not other else None
    key = "ask_field" if ask_now else "confirm_outside" if draft.outside_area else "confirm_draft"
    update = {"answers": answers, "questions": questions.show(domain, pending), "missing_details": [*other, *pending], "asking": ask_now,
              "ready_to_confirm": not other and not pending}
    before = draft.replies[-1] if draft.replies else None
    if not other and not draft.emergency and (before is None or (before.key, before.field) != (key, ask_now)):
        now = Reply(key=key, category_id=draft.category_suggestion.category_id if draft.category_suggestion else None,
                    taluka=draft.location.taluka, field=ask_now)
        replies = [*draft.replies, now]
        text = say_again(now, lang, domain)
        update |= {"replies": replies, "reply_text": text, "reply_ref": f"reply:{len(replies) - 1}", "follow_up": text if ask_now else None}
    return draft.model_copy(update=update), refused
