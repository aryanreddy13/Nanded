"""Which place did the citizen name? Matching for the domain's own places (its officers' talukas and localities) and,
where the domain lists them (`files.places`), every other taluka of the state.

The portal's own places win. A name that several districts share is asked about, never guessed, and a name that is
also an ordinary word ("Pen", "मूल") counts only when it stands alone or beside a word such as "taluka"."""
import difflib
import re
from dataclasses import dataclass, field

from app.core.models.closure import haversine_km
from app.domain.models import DomainConfig, Place

_DEVA = "\u0900-\u0963\u0966-\u097f"
_START, _END = rf"(?<![\w{_DEVA}])", rf"(?![\w{_DEVA}])"
_CASE = "(?:त|ात|मध्ये|मधील|मधे|च्या|चा|ची|चे|ला|हून|येथे|तील)?"  # Marathi case endings written onto the name
_CUE = r"(?:taluka|tahsil|tehsil|taluk|city|town|district|तालुका|तालुक्यात|तालुक्यातील|तहसील|शहर|शहरात|जिल्हा|जिल्ह्यात|जिला|जिले)"
_CUE_RE = re.compile(rf"{_START}(?:{_CUE}|ता\.){_END}|\b(?:block)\b", re.I)


NEAR_KM = 50.0  # further than this from every known town: do not guess


@dataclass
class PlaceHit:
    taluka: str | None = None
    locality: str | None = None
    choices: list[str] = field(default_factory=list)  # places that share the name the citizen used


def home_talukas(domain: DomainConfig) -> set[str]:
    talukas = {loc.taluka for loc in domain.localities}
    for dep in domain.departments.values():
        talukas |= set(dep.jurisdiction_talukas)
    return talukas


def nearest_taluka(lat: float, lon: float, domain: DomainConfig) -> str | None:
    """The taluka whose main town is closest. Close to a border it can be the neighbour, so the citizen checks it."""
    near = min(((haversine_km(lat, lon, p.lat, p.lon), p.id) for p in domain.places
                if p.lat is not None and p.lon is not None), default=None)
    return near[1] if near and near[0] <= NEAR_KM else None


def is_outside(domain: DomainConfig, taluka: str | None) -> bool:
    """A known place that none of this portal's departments covers."""
    return taluka is not None and taluka not in home_talukas(domain) and any(p.id == taluka for p in domain.places)


def _inflected(form: str) -> str:
    """The name as written in a sentence. Marathi names in -ा or -े change before a case ending: पुणे, पुण्यात."""
    plain = re.escape(form) + _CASE
    if form[-1] not in "ाे":
        return plain
    stem = form[:-2] + "ऱ" if form[-2] == "र" else form[:-1]
    return rf"(?:{plain}|{re.escape(stem)}्या{_CASE})"


class _Index:
    def __init__(self, domain: DomainConfig):
        self.home = home_talukas(domain)
        self.localities = {loc.locality.lower(): (loc.taluka, loc.locality) for loc in domain.localities}
        self.home_forms: dict[str, str] = {t.lower(): t for t in self.home}
        for taluka, aliases in domain.place_aliases.items():
            if taluka in self.home:
                self.home_forms.update({a.lower(): taluka for a in aliases})
        self.ids = {t.lower(): t for t in self.home} | {p.id.lower(): p.id for p in domain.places}
        self.state: dict[str, list[Place]] = {}
        self.cue_only: set[str] = set()
        for p in domain.places:
            if p.id in self.home:
                continue
            for f in {p.name, p.name_mr, *p.aliases}:
                self.state.setdefault(f.lower(), []).append(p)
            self.cue_only |= {f.lower() for f in p.needs_cue}
        by_length = sorted(self.state, key=len, reverse=True)
        self.state_re = {f: re.compile(rf"{_START}{_inflected(f)}{_END}", re.I) for f in by_length}
        self.latin = [f for f in self.state if f.isascii() and len(f) >= 6 and f not in self.cue_only]
        self.near = {p.id: {p.district.lower(), p.district_mr.lower()} for p in domain.places}


_INDEXES: dict[int, tuple[DomainConfig, _Index]] = {}


def _index(domain: DomainConfig) -> _Index:
    hit = _INDEXES.get(id(domain))
    if hit is None or hit[0] is not domain:
        if len(_INDEXES) > 8:
            _INDEXES.clear()
        hit = _INDEXES[id(domain)] = (domain, _Index(domain))
    return hit[1]


def _settle(idx: _Index, form: str, text: str) -> PlaceHit:
    """The place a state-wide name stands for; a shared name is settled only by its district being named too."""
    places = idx.state[form]
    if len(places) == 1:
        return PlaceHit(taluka=places[0].id)
    named = [p for p in places if any(re.search(rf"{_START}{re.escape(d)}", text, re.I) for d in idx.near[p.id])]
    if len(named) == 1:
        return PlaceHit(taluka=named[0].id)
    return PlaceHit(choices=sorted(p.id for p in places))


def _home_fuzzy(idx: _Index, word: str) -> str | None:
    names = {loc: t for loc, (t, _) in idx.localities.items()} | idx.home_forms
    close = difflib.get_close_matches(word, list(names), n=1, cutoff=0.80)
    return names[close[0]] if close else None


def match_name(name: str, domain: DomainConfig, context: str = "") -> PlaceHit:
    """A name on its own: the model's answer, a picked option or a one-word reply. Spelling variants are allowed."""
    idx = _index(domain)
    if name.strip().lower() in idx.ids:
        return PlaceHit(taluka=idx.ids[name.strip().lower()])
    low = _CUE_RE.sub("", name).strip(" ,.-").lower()
    if not low:
        return PlaceHit()
    if low in idx.home_forms:
        return PlaceHit(taluka=idx.home_forms[low])
    if low in idx.localities:
        return PlaceHit(*idx.localities[low])
    if low in idx.state:
        return _settle(idx, low, f"{name} {context}")
    home = _home_fuzzy(idx, low)
    if home:
        return PlaceHit(taluka=home)
    close = difflib.get_close_matches(low, idx.latin, n=1, cutoff=0.86)
    return _settle(idx, close[0], f"{name} {context}") if close else PlaceHit()


def match_text(text: str, domain: DomainConfig, spelling: bool = True) -> PlaceHit:
    """A place inside a sentence, without the model. Most exact first; the portal's own places before the rest.
    `spelling=False`: only names written as known, for a use where a wrong guess ("adhuri" for Mahur) would do harm."""
    idx = _index(domain)
    low = text.strip().lower()
    if low in idx.ids:
        return PlaceHit(taluka=idx.ids[low])
    shared = PlaceHit()
    for form, places in idx.state.items():  # "Malegaon, Nashik" is not the village Malegaon in this district
        if len(places) > 1 and idx.state_re[form].search(text):
            hit = _settle(idx, form, text)
            if hit.taluka:
                return hit
            if form not in idx.cue_only and form not in idx.localities:
                shared = hit
    for loc in sorted(idx.localities, key=len, reverse=True):
        if re.search(rf"(?<!\w){re.escape(loc)}(?!\w)", low):
            return PlaceHit(*idx.localities[loc])
    for form in sorted(idx.home_forms, key=len, reverse=True):
        if re.search(rf"(?<!\w){re.escape(form)}(?!\w)", low):
            return PlaceHit(taluka=idx.home_forms[form])
    whole = _CUE_RE.sub("", low).strip(" ,.-")
    # An alias stands for a whole city ("Mumbai"), so a taluka's own name ("Andheri") is the closer answer.
    found: list[tuple[bool, PlaceHit]] = []
    for form, rx in idx.state_re.items():
        m = rx.search(text)
        if m is None:
            continue
        if form in idx.cue_only and form != whole:
            around = text[max(0, m.start() - 12):m.start()] + " | " + text[m.end():m.end() + 14]
            if not _CUE_RE.search(around):
                continue
        hit = _settle(idx, form, text)
        if hit.taluka:
            own = any(form in (p.name.lower(), p.name_mr.lower()) for p in idx.state[form])
            found.append((own, hit))
        else:
            shared = hit
    if found:
        return next((h for own, h in found if own), found[0][1])
    if shared.choices or not spelling:
        return shared
    for token in re.findall(r"[^\s,.;:!?।]+", low):
        if len(token) >= 4:
            home = _home_fuzzy(idx, token)
            if home:
                return PlaceHit(taluka=home)
            close = difflib.get_close_matches(token, idx.latin, n=1, cutoff=0.90)
            if close:
                return _settle(idx, close[0], text)
    return PlaceHit()


def place_label(taluka: str, domain: DomainConfig, lang: str) -> str:
    """The place's name in the citizen's language, with the English name beside it."""
    if lang not in ("mr", "hi"):
        return taluka
    aliases = domain.place_aliases.get(taluka, [])
    local = aliases[min(lang == "hi", len(aliases) - 1)] if aliases else next(
        (p.name_mr for p in domain.places if p.id == taluka), None)
    return f"{local} ({taluka})" if local and local != taluka else taluka


def place_text(taluka: str | None, locality: str | None, domain: DomainConfig, lang: str) -> str:
    """The whole place for the citizen to check: locality, taluka and district."""
    if not taluka:
        return locality or ""
    p = next((p for p in domain.places if p.id == taluka), None)
    district = "" if p is None else p.district if lang not in ("mr", "hi") else p.district_mr
    parts = [locality, place_label(taluka, domain, lang), district if p and p.district != p.name else ""]
    return ", ".join(dict.fromkeys(x for x in parts if x))


def options(domain: DomainConfig, lang: str, first: list[str] = ()) -> list[tuple[str, str, str, str]]:
    """(id, label, district, other names) of every place to choose from: likely ones, then the portal's own, then by district."""
    home = home_talukas(domain)
    where = {p.id: p for p in domain.places}

    def district(taluka: str) -> str:
        p = where.get(taluka)
        return "" if p is None else p.district if lang not in ("mr", "hi") else f"{p.district_mr} ({p.district})"

    rest = sorted((p.id for p in domain.places if p.id not in home), key=lambda t: (where[t].district, t))
    ordered = [*first, *(t for t in sorted(home) if t not in first), *(t for t in rest if t not in first)]
    return [(t, place_label(t, domain, lang), district(t), " ".join(where[t].aliases) if t in where else "") for t in ordered]
