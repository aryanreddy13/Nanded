"""Intake agent: turns citizen text (mr/hi/en) into a structured draft and asks follow-ups.

The LLM only ever sees redacted text (RULE-6). Category and place must exist in the domain config;
anything else is treated as missing. If the LLM fails, the citizen can still submit with a
description and a taluka, and a human picks the category (RULE-12).
"""
import difflib
import logging
import re
import uuid
from functools import lru_cache

import yaml
from pydantic import BaseModel

from app.agents.i18n import t
from app.config import REPO_ROOT
from app.domain.models import DomainConfig
from app.llm.base import LLMError, LLMProvider
from app.llm.schemas import IntakeDraftLLM
from app.privacy.redact import redact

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
    reply_audio_url: str | None = None
    latency_ms: dict[str, float] = {}
    asked_counts: dict[str, int] = {}
    taluka_options: list[TalukaOption] = []
    category_options: list[CategoryOption] = []
    out_of_jurisdiction: bool = False
    allow_unverified_location: bool = False
    allow_human_review_submit: bool = False
    detected_place: str | None = None
    emergency: bool = False
    emergency_banner: str | None = None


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


def _places(domain: DomainConfig) -> tuple[set[str], dict[str, str]]:
    talukas = {loc.taluka for loc in domain.localities}
    for dep in domain.departments.values():
        talukas |= set(dep.jurisdiction_talukas)
    locality_to_taluka = {loc.locality.lower(): loc.taluka for loc in domain.localities}
    return talukas, locality_to_taluka


def _taluka_options(domain: DomainConfig, lang: str) -> list[TalukaOption]:
    talukas, _ = _places(domain)
    idx = 0 if lang == "mr" else (1 if lang == "hi" else -1)
    out = []
    for tal in sorted(talukas):
        aliases = domain.place_aliases.get(tal, [])
        label = aliases[idx] if (0 <= idx < len(aliases)) else (aliases[0] if idx >= 0 and aliases else tal)
        if label != tal:
            label = f"{label} ({tal})"
        out.append(TalukaOption(id=tal, label=label))
    return out


def _fuzzy_taluka(candidate: str, domain: DomainConfig) -> str | None:
    """Match spelling variants / suffixes ('Loha taluka', 'Lohaa', 'Ardhapoor', 'लोहा') against configured talukas."""
    talukas, loc_map = _places(domain)
    cleaned = re.sub(r"\b(taluka|tahsil|tehsil|district|block)\b", "", candidate, flags=re.I)
    cleaned = re.sub(r"(तालुका|जिल्हा|ता\.)", "", cleaned).strip(" ,.-")
    if not cleaned:
        return None
    low = cleaned.lower()
    for tal in talukas:
        if tal.lower() == low:
            return tal
    if low in loc_map:
        return loc_map[low]
    for tal, aliases in domain.place_aliases.items():
        if tal in talukas and any(a == cleaned or a.lower() == low for a in aliases):
            return tal

    lookup: dict[str, str] = {tal.lower(): tal for tal in talukas}
    for loc_l, tal in loc_map.items():
        lookup.setdefault(loc_l, tal)
    for tal, aliases in domain.place_aliases.items():
        if tal in talukas:
            for a in aliases:
                lookup.setdefault(a.lower(), tal)

    matches = difflib.get_close_matches(low, list(lookup.keys()), n=1, cutoff=0.80)
    if matches:
        return lookup[matches[0]]
    return None


def _match_place(text: str, domain: DomainConfig) -> Location:
    """Deterministic place match: exact locality -> exact taluka -> Devanagari alias -> fuzzy word match."""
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
    for token in re.findall(r"[^\s,.;:!?]+", text):
        if len(token) >= 4:
            hit = _fuzzy_taluka(token, domain)
            if hit:
                return Location(taluka=hit)
    return Location()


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


def _family_options(text: str, domain: DomainConfig, lang: str = "en") -> list[CategoryOption]:
    """Match category family keywords from config/intake_rules.yaml against Category Master (no hard-coded IDs)."""
    cfg = _intake_rules().get("category_families") or {}
    low = text.lower()
    for fam in cfg.values():
        kws = fam.get("keywords") or []
        substr = str(fam.get("match") or "").lower()
        if substr and any(str(k).lower() in low for k in kws):
            matches = [
                CategoryOption(category_id=c.category_id, label=_cat_label(c, domain, lang))
                for c in sorted(domain.categories.values(), key=lambda x: x.category_id)
                if substr in c.category.lower() or substr in c.subcategory.lower()
            ]
            if matches:
                return matches
    return []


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
    talukas = _cached_talukas_str(domain.name, tuple(sorted(_places(domain)[0])))
    return (
        "You turn a citizen's grievance into a structured draft. Text may be Marathi, Hindi or English and is "
        "already redacted (placeholders like [PHONE] are intentional). Choose category_id ONLY from this list, or "
        f"null if unsure:\n{cats}\nUse a taluka ONLY from: {talukas} (English spelling), or null. "
        "Give locality in English if mentioned. List missing_details the officer would need. "
        "Detect language (mr/hi/en). summary_en: one neutral English sentence. english_text: a faithful, complete English translation of the whole complaint in plain words (keep placeholders, add nothing). Never judge whether the complaint is "
        "valid, never reject it, never decide legal liability."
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


def build_draft(text: str, language: str | None, domain: DomainConfig, llm: LLMProvider,
                session_draft: dict | None = None) -> DraftOut:
    prev = DraftOut(**session_draft) if session_draft else None
    raw = f"{prev.raw_text}\n{text}".strip() if prev else text.strip()
    redacted = redact(raw).text
    detected = detect_language(text, language)
    lang = detected or (prev.language if prev else None)

    explicit_cid = _match_category_token(text, domain)
    pre_place = _match_place(text, domain)
    prev_cat = prev.category_suggestion if prev else None
    prev_loc = prev.location if prev else Location()
    fam_candidates = _family_options(raw, domain, "en")
    candidate_ids = {o.category_id for o in fam_candidates} if fam_candidates else None

    # Fast path: skip LLM when category & taluka are already resolved deterministically
    skip_llm = (
        (explicit_cid is not None and (pre_place.taluka is not None or prev_loc.taluka is not None))
        or (prev_cat is not None and pre_place.taluka is not None and len(raw) >= MIN_DESCRIPTION)
    )

    llm_input = redacted
    if prev:
        ctx_parts = [
            f"category={prev.category_suggestion.category_id if prev.category_suggestion else 'none'}",
            f"taluka={prev.location.taluka or 'none'}",
        ]
        if prev.english_text:
            ctx_parts.append(f"english_so_far={prev.english_text}")
        llm_input = f"[Draft context: {', '.join(ctx_parts)}]\n{redacted}"

    llm_out: IntakeDraftLLM | None = None
    review_hint = None
    if not skip_llm:
        try:
            llm_out = llm.structured(_system_prompt(domain, candidate_ids), llm_input, IntakeDraftLLM, timeout_s=8.0)
        except LLMError as e:
            review_hint = "rate_limit_busy" if "rate_limit_busy" in str(e) else "llm_unavailable"

    lang = lang or (llm_out.language if llm_out else "en")
    talukas, loc_map = _places(domain)

    # Category: explicit chip ID -> LLM answer (if confident/detailed) -> previous.
    suggestion = prev.category_suggestion if prev else None
    if explicit_cid:
        cat = domain.categories[explicit_cid]
        suggestion = CategorySuggestion(category_id=cat.category_id, label=_cat_label(cat, domain, lang),
                                        confidence=0.95)
    elif llm_out and llm_out.category_id in domain.categories:
        if len(raw.split()) < 4 and llm_out.confidence < 0.55 and suggestion is None:
            suggestion = None
        else:
            cat = domain.categories[llm_out.category_id]
            suggestion = CategorySuggestion(category_id=cat.category_id, label=_cat_label(cat, domain, lang),
                                            confidence=llm_out.confidence)

    # Place: LLM answer (exact or fuzzy) -> previous -> deterministic/fuzzy match on raw text.
    location = prev.location if prev else Location()
    out_of_jurisdiction = bool(prev and prev.out_of_jurisdiction)
    detected_place = prev.detected_place if prev else None
    if llm_out:
        loc = (llm_out.locality or "").strip()
        tal = (llm_out.taluka or "").strip()
        if loc.lower() in loc_map:
            location = Location(taluka=loc_map[loc.lower()], locality=loc)
            out_of_jurisdiction = False
        elif tal in talukas:
            location = Location(taluka=tal, locality=location.locality if location.taluka == tal else None)
            out_of_jurisdiction = False
        else:
            fuzzy = _fuzzy_taluka(tal, domain) or _fuzzy_taluka(loc, domain)
            if fuzzy:
                location = Location(taluka=fuzzy, locality=loc or None)
                out_of_jurisdiction = False
            elif tal or loc:
                out_of_jurisdiction = True
                detected_place = tal or loc
    if not location.taluka:
        matched = _match_place(raw, domain)
        if matched.taluka:
            location = matched
            out_of_jurisdiction = False

    asked = dict(prev.asked_counts) if prev else {}
    missing = []
    if suggestion is None and review_hint is None:
        missing.append("category")
    if not location.taluka:
        missing.append("taluka")
    if len(raw) < MIN_DESCRIPTION and asked.get("description", 0) < MAX_ASK_PER_FIELD:
        missing.append("description")

    follow_up: str | None = None
    taluka_options: list[TalukaOption] = []
    category_options: list[CategoryOption] = []
    allow_unverified = False
    allow_human_review = False

    if missing:
        first_missing = missing[0]
        asked[first_missing] = min(MAX_ASK_PER_FIELD, asked.get(first_missing, 0) + 1)
        if first_missing == "category":
            fam_opts = _family_options(raw, domain, lang)
            if fam_opts:
                category_options = fam_opts
                follow_up = t("choose_subcategory", lang)
            elif asked["category"] >= MAX_ASK_PER_FIELD:
                category_options = [
                    CategoryOption(category_id=c.category_id, label=_cat_label(c, domain, lang))
                    for c in sorted(domain.categories.values(), key=lambda x: x.category_id)[:8]
                    if not c.sensitive
                ]
                allow_human_review = True
                follow_up = t("human_review_offer", lang)
            else:
                follow_up = t("ask_category", lang)
        elif first_missing == "taluka" and (out_of_jurisdiction or asked["taluka"] >= MAX_ASK_PER_FIELD):
            taluka_options = _taluka_options(domain, lang)
            allow_unverified = True
            follow_up = (
                t("out_of_jurisdiction", lang, domain=domain.name.title())
                if out_of_jurisdiction
                else t("choose_taluka_or_unverified", lang)
            )
        else:
            follow_up = t(f"ask_{first_missing}", lang)

    ready = not missing
    if review_hint:
        reply = follow_up or t("rate_limit_busy" if review_hint == "rate_limit_busy" else "llm_unavailable", lang)
    else:
        reply = follow_up or t("confirm_draft", lang)

    eng = _english_text(llm_out, prev, redacted, lang, location)
    emergency = bool((prev and prev.emergency) or _check_emergency(f"{raw} {eng}"))
    emergency_banner = t("emergency_banner", lang) if emergency else None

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
        english_text=eng,
        sentiment=(llm_out.sentiment if llm_out else (prev.sentiment if prev else "calm")),
        missing_details=missing,
        follow_up=follow_up,
        ready_to_confirm=ready,
        shield=shield,
        reply_text=reply,
        review_hint=review_hint,
        asked_counts=asked,
        taluka_options=taluka_options,
        category_options=category_options,
        out_of_jurisdiction=out_of_jurisdiction,
        allow_unverified_location=allow_unverified,
        allow_human_review_submit=allow_human_review,
        detected_place=detected_place,
        emergency=emergency,
        emergency_banner=emergency_banner,
    )
