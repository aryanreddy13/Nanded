"""A government scheme that may fit a complaint: which one, what to ask, and what the answers mean.

Fixed rules from config/<domain>/schemes.yaml, no model. A suggestion only: the office that runs the scheme decides (RULE-7).
What the citizen answers is used for one reply and never stored or logged."""
import re
from datetime import date
from functools import lru_cache
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.config import REPO_ROOT
from app.domain.models import FieldDef
from app.rules.questions import clean


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Said(_Frozen):
    en: str = Field(min_length=1)
    hi: str = Field(min_length=1)
    mr: str = Field(min_length=1)


class Rule(_Frozen):
    then: Literal["no", "check", "tip"]
    why: Said
    is_: bool | str | None = Field(default=None, alias="is")
    from_: int | None = Field(default=None, alias="from")

    def fits(self, value) -> bool:
        return value >= self.from_ if self.from_ is not None else value == self.is_


class Ask(_Frozen):
    id: str
    type: Literal["boolean", "enum", "integer"]
    prompt: Said
    low: int | None = None
    high: int | None = None
    options: dict[str, Said] = {}
    rules: tuple[Rule, ...] = ()

    @property
    def field(self) -> FieldDef:
        return FieldDef(field_id=self.id, prompt=self.prompt.en, type=self.type, low=self.low, high=self.high, options=tuple(self.options))

    @model_validator(mode="after")
    def _can_be_answered(self):
        if self.type == "integer" and (self.low is None or self.high is None):
            raise ValueError(f"{self.id}: a number needs low and high")
        for r in self.rules:
            if clean(self.field, r.is_ if r.from_ is None else r.from_) is None:
                raise ValueError(f"{self.id}: a rule for an answer nobody can give")
        return self


class Scheme(_Frozen):
    id: str
    categories: tuple[str, ...]
    words: tuple[str, ...]
    any_category: bool = False
    until: date | None = None
    source: str
    link: str = Field(pattern=r"^https://")
    phone: str | None = None
    name: Said
    benefit: Said
    apply: Said
    documents: tuple[Said, ...]
    questions: tuple[Ask, ...] = Field(min_length=1)


@lru_cache
def load(domain_name: str) -> dict[str, Scheme]:
    p = REPO_ROOT / "config" / domain_name / "schemes.yaml"
    rows = (yaml.safe_load(p.read_text(encoding="utf-8")) or {}).get("schemes", []) if p.exists() else []
    return {s.id: s for s in (Scheme(**r) for r in rows)}


def texts(s: Scheme) -> list[dict]:
    """Every text a citizen can see."""
    asked = [t for q in s.questions for t in (q.prompt, *q.options.values(), *(r.why for r in q.rules))]
    return [t.model_dump() for t in (s.name, s.benefit, s.apply, *s.documents, *asked)]


def _has(words: tuple[str, ...], text: str) -> bool:
    # \w does not count the vowel signs of Hindi and Marathi, so those are named.
    return any(re.search(rf"(?<![\w\u0900-\u097F]){re.escape(w.lower())}(?![\w\u0900-\u097F])", text) for w in words)


def pick(domain_name: str, category_id: str | None, text: str, *, sensitive: bool, today: date) -> Scheme | None:
    """The one scheme to suggest, or none. The citizen's own words count more than the category."""
    text = text.lower()
    now = [s for s in load(domain_name).values() if s.until is None or today <= s.until]
    said = next((s for s in now if (s.any_category or not sensitive) and _has(s.words, text)), None)
    return said or (None if sensitive else next((s for s in now if category_id in s.categories), None))


def show(s: Scheme) -> dict:
    return {"id": s.id, "label_kind": "recommendation", "name": s.name.model_dump(), "benefit": s.benefit.model_dump(),
            "questions": [{"id": q.id, "type": q.type, "low": q.low, "high": q.high, "prompt": q.prompt.model_dump(),
                           "options": [{"value": v, "label": t.model_dump()} for v, t in q.options.items()]} for q in s.questions]}


def refused(s: Scheme, answers: dict) -> list[str]:
    """Questions without a valid answer."""
    return [q.id for q in s.questions if clean(q.field, answers.get(q.id)) is None]


def decide(s: Scheme, answers: dict) -> dict:
    """What valid answers mean: "likely", "check" (the office has to look) or "unlikely"."""
    hit = [r for q in s.questions for r in q.rules if r.fits(answers[q.id])]
    no, check, tips = ([r.why.model_dump() for r in hit if r.then == kind] for kind in ("no", "check", "tip"))
    return {"result": "unlikely" if no else "check" if check else "likely", "reasons": no or check, "tips": [] if no else tips,
            "documents": [d.model_dump() for d in s.documents], "apply": s.apply.model_dump(), "link": s.link, "phone": s.phone}
