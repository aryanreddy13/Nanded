"""PII redaction for text in Marathi, Hindi and English (RULE-6).

Layers, in priority order (an earlier match wins an overlap):
  1. Aadhaar (12 digits passing Verhoeff), phone ((+91)?[6-9]\\d{9}, separators allowed), email,
     vehicle numbers, PIN codes after a cue word, GPS coordinates, house/plot addresses.
  2. Names after a cue phrase ("my name is", "माझे नाव", "मेरा नाम", "Mr", "neighbour"...).
  3. Presidio PERSON (English), only when presidio is installed (ML extras).

Matching runs on a copy with Devanagari digits mapped to ASCII. The mapping is 1:1 per character,
so spans found on the copy apply to the original text unchanged.
"""
from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass, field

from app.privacy.verhoeff import verhoeff_valid

_DEVANAGARI_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")
_SEP = r"[\s-]?"

AADHAAR_RE = re.compile(rf"(?<!\d)\d{{4}}{_SEP}\d{{4}}{_SEP}\d{{4}}(?!\d)")
PHONE_RE = re.compile(rf"(?<![\d+])(?:\+?91{_SEP}|0{_SEP})?[6-9](?:{_SEP}\d){{9}}(?!\d)")
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
VEHICLE_RE = re.compile(rf"\b[A-Z]{{2}}{_SEP}\d{{1,2}}{_SEP}[A-Z]{{1,3}}{_SEP}\d{{4}}\b", re.IGNORECASE)
PIN_RE = re.compile(r"(?i:pin\s*code|pincode|pin|पिन\s*कोड|पिनकोड|पिन)\s*[:\-]?\s*([1-9]\d{5})(?!\d)")
GPS_RE = re.compile(r"(?<![\d.])-?\d{1,3}\.\d{4,}\s*,\s*-?\d{1,3}\.\d{4,}(?![\d.])")
ADDRESS_RE = re.compile(
    r"(?i:house\s*no\.?|h\.?\s*no\.?|plot\s*no\.?|flat\s*no\.?|door\s*no\.?|घर\s*(?:क्रमांक|नंबर|नं\.?)|मकान\s*(?:नंबर|नं\.?)|प्लॉट\s*(?:क्रमांक|नंबर))"
    r"\s*[:\-]?\s*\d+[A-Za-z]?(?:\s*/\s*\d+)?"
)

_LATIN_NAME = r"[A-Z][a-z]+(?:\s+[A-Z][a-z]+)?"
_DEVA_WORD = r"[ऀ-ॿ]+"
LATIN_CUE_RE = re.compile(
    r"(?i:my\s+name\s+is|name\s*:|my\s+neighbou?r|neighbou?r|mr\.?|mrs\.?|ms\.?|shri|smt\.?|dr\.?)\s+(" + _LATIN_NAME + r")"
)
DEVA_CUE_RE = re.compile(r"(?:माझे\s+नाव|माझं\s+नाव|मेरा\s+नाम|नाव\s*:|नाम\s*:)\s+(" + _DEVA_WORD + r"(?:\s+" + _DEVA_WORD + r")?)")
_place_allowlist: set[str] = set()


def set_place_allowlist(names) -> None:
    """Taluka / locality names from the domain config are never redacted (they drive routing)."""
    global _place_allowlist
    _place_allowlist = {n.strip() for n in names if n and n.strip()}


def allowlist_from_domain(domain) -> set[str]:
    names = {loc.taluka for loc in domain.localities} | {loc.locality for loc in domain.localities}
    for dep in domain.departments.values():
        names |= set(dep.jurisdiction_talukas)
    for off in domain.officers.values():
        names |= set(off.jurisdiction_talukas)
    for aliases in getattr(domain, "place_aliases", {}).values():
        names |= set(aliases)
    for p in getattr(domain, "places", []):
        names |= {p.id, p.name, p.name_mr, p.district, p.district_mr, *p.aliases}
    return names


_DEVA_STOP = {"आहे", "है", "हूं", "हूँ", "आहेत", "हैं", "असून", "और", "आणि"}


@dataclass
class RedactionResult:
    text: str
    entities: list[tuple[str, str]] = field(default_factory=list)  # (type, placeholder); never originals


@dataclass
class _Span:
    start: int
    end: int
    kind: str
    value: str = ""


def _normalise(text: str) -> str:
    return text.translate(_DEVANAGARI_DIGITS)


def _structured_spans(norm: str) -> list[_Span]:
    spans: list[_Span] = []
    for m in AADHAAR_RE.finditer(norm):
        if verhoeff_valid(re.sub(r"\D", "", m.group())):
            spans.append(_Span(m.start(), m.end(), "AADHAAR"))
    for m in PHONE_RE.finditer(norm):
        spans.append(_Span(m.start(), m.end(), "PHONE"))
    for m in EMAIL_RE.finditer(norm):
        spans.append(_Span(m.start(), m.end(), "EMAIL"))
    for m in VEHICLE_RE.finditer(norm):
        spans.append(_Span(m.start(), m.end(), "VEHICLE"))
    for m in PIN_RE.finditer(norm):
        spans.append(_Span(m.start(1), m.end(1), "PIN"))
    for m in GPS_RE.finditer(norm):
        spans.append(_Span(m.start(), m.end(), "LOCATION"))
    for m in ADDRESS_RE.finditer(norm):
        spans.append(_Span(m.start(), m.end(), "LOCATION"))
    return spans


def _name_spans(text: str) -> list[_Span]:
    spans: list[_Span] = []
    for m in LATIN_CUE_RE.finditer(text):
        spans.append(_Span(m.start(1), m.end(1), "PERSON", m.group(1)))
    for m in DEVA_CUE_RE.finditer(text):
        words = m.group(1).split()
        if words and words[-1] in _DEVA_STOP:
            words = words[:-1]
        if not words or words[0] in _DEVA_STOP:
            continue
        name = " ".join(words)
        spans.append(_Span(m.start(1), m.start(1) + len(name), "PERSON", name))
    spans.extend(_presidio_person_spans(text))
    return spans


_presidio = None
_presidio_failed = False


def _presidio_person_spans(text: str) -> list[_Span]:
    """Optional English PERSON detection; silently skipped when presidio is not installed."""
    global _presidio, _presidio_failed
    if _presidio_failed or not re.search(r"[A-Za-z]", text):
        return []
    try:
        if _presidio is None:
            from presidio_analyzer import AnalyzerEngine  # type: ignore[import-not-found]

            _presidio = AnalyzerEngine()
        results = _presidio.analyze(text=text, entities=["PERSON"], language="en")
    except Exception:  # not installed, or model missing: regex layers still run
        _presidio_failed = True
        return []
    return [_Span(r.start, r.end, "PERSON", text[r.start:r.end]) for r in results if r.score >= 0.6]


def _merge(spans: list[_Span]) -> list[_Span]:
    """Keep earlier-listed (higher-priority) spans; drop any later span that overlaps one kept."""
    kept: list[_Span] = []
    for s in spans:
        if all(s.end <= k.start or s.start >= k.end for k in kept):
            kept.append(s)
    return sorted(kept, key=lambda s: s.start)


def redact(text: str, *, known_localities: Iterable[str] = ()) -> RedactionResult:
    if not text:
        return RedactionResult(text=text or "")
    norm = _normalise(text)
    allow = _place_allowlist | {n.strip() for n in known_localities if n}
    names = [s for s in _name_spans(text) if s.value.strip() not in allow]
    spans = _merge(_structured_spans(norm) + names)
    persons: dict[str, str] = {}
    pieces, entities, cursor = [], [], 0
    for s in spans:
        if s.kind == "PERSON":
            placeholder = persons.setdefault(s.value, f"[PERSON_{len(persons) + 1}]")
        elif s.kind == "LOCATION":
            placeholder = "[LOCATION_REDACTED]"
        else:
            placeholder = f"[{s.kind}]"
        pieces.append(text[cursor:s.start])
        pieces.append(placeholder)
        entities.append((s.kind, placeholder))
        cursor = s.end
    pieces.append(text[cursor:])
    out = "".join(pieces)
    # Second pass catches a name repeated without its cue ("Ravi Patil ... Ravi Patil").
    for name, placeholder in persons.items():
        out = re.sub(rf"(?<!\w){re.escape(name)}(?!\w)", placeholder, out)
    return RedactionResult(text=out, entities=entities)


def contains_pii(text: str) -> bool:
    """Post-redaction guard: True if any structured identifier is still detectable."""
    if not text:
        return False
    return bool(_structured_spans(_normalise(text))) or bool(
        [s for s in _name_spans(text) if not s.value.startswith("[") and s.value.strip() not in _place_allowlist]
    )
