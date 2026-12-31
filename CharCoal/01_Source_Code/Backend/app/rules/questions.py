"""The extra questions a policy asks about a complaint: which are still open, and whether an answer is a valid one."""
import json
import re
from functools import lru_cache

import yaml
from sqlmodel import select

from app.config import REPO_ROOT
from app.core.dates import aware
from app.db.models import PolicyChange
from app.domain.models import Category, DomainConfig, FieldDef
from app.privacy.redact import redact

MAX_TEXT = 300
LANGS = ("en", "hi", "mr")
_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")


def clean(f: FieldDef, value):
    """The answer in its stored form, or None when it is not a valid one. Strict: "yes" is not a boolean here."""
    if f.type == "text":
        return redact(value.strip()).text[:MAX_TEXT] or None if isinstance(value, str) and value.strip() else None
    if f.type == "integer":
        if isinstance(value, bool) or not (isinstance(value, int) or isinstance(value, float) and value.is_integer()):
            return None
        return int(value) if f.low <= value <= f.high else None
    if f.type == "boolean":
        return value if isinstance(value, bool) else None
    return value if isinstance(value, str) and value in f.options else None


def open_questions(domain: DomainConfig, cat: Category | None, answers: dict) -> list[str]:
    """Required fields without a valid answer under the active definitions."""
    return [f for f in cat.required_fields if clean(domain.fields[f], answers.get(f)) is None] if cat else []


def to_ask(domain: DomainConfig, cat: Category | None, answers: dict) -> list[str]:
    """The open questions a citizen is asked: without those that `questions_off` in domain.yaml turns off."""
    return [f for f in open_questions(domain, cat, answers) if f not in domain.questions_off]


@lru_cache
def _catalog(domain_name: str) -> dict:
    p = REPO_ROOT / "config" / domain_name / "i18n_catalog.yaml"
    return (yaml.safe_load(p.read_text(encoding="utf-8")) or {}) if p.exists() else {}


def _words(domain_name: str) -> dict:
    return _catalog(domain_name).get("fields") or {}


def department_names(domain: DomainConfig, department_id: str | None) -> dict[str, str] | None:
    d = domain.departments.get(department_id or "")
    if d is None:
        return None
    said = (_catalog(domain.name).get("departments") or {}).get(department_id) or {}
    return {lang: d.department_name if lang == "en" else said.get(lang) or d.department_name for lang in LANGS}


def case_changes(session, domain: DomainConfig, grievance_id: str) -> list[dict]:
    """What each policy update changed in this case, oldest first, in every language. Read on the public tracking page:
    says nothing about officers or about who applied the update."""
    out = []
    for r in session.exec(select(PolicyChange).where(PolicyChange.grievance_id == grievance_id).order_by(PolicyChange.version)):
        asks = [f for f in json.loads(r.asks_json) if f in domain.fields and f not in domain.questions_off]
        if r.old_department_id == r.new_department_id and r.old_due_at == r.new_due_at and not asks:
            continue
        out.append({"version": r.version, "at": aware(r.at), "due_at": [aware(r.old_due_at), aware(r.new_due_at)], "asks": show(domain, asks),
                    "department": [department_names(domain, d) or (dict.fromkeys(LANGS, d) if d else None) for d in (r.old_department_id, r.new_department_id)]})
    return out


def prompt(domain: DomainConfig, f: FieldDef, lang: str) -> str:
    """In the citizen's language where config/<domain>/i18n_catalog.yaml has it; a new question is asked as written."""
    said = _words(domain.name).get(f.field_id) or {}
    return f.prompt if lang == "en" else said.get(lang) or f.prompt


def option(domain: DomainConfig, f: FieldDef, value: str, lang: str) -> str:
    said = ((_words(domain.name).get(f.field_id) or {}).get("options") or {}).get(value) or {}
    return said.get(lang) or value.replace("_", " ").capitalize()


def show(domain: DomainConfig, ids: list[str]) -> list[dict]:
    """The questions for a form, in every language, so that changing the language needs no new request."""
    out = []
    for f in (domain.fields[i] for i in ids if i in domain.fields):
        out.append({"id": f.field_id, "type": f.type, "low": f.low, "high": f.high,
                    "prompt": {lang: prompt(domain, f, lang) for lang in LANGS},
                    "options": [{"value": o, "label": {lang: option(domain, f, o, lang) for lang in LANGS}} for o in f.options]})
    return out


def heard(domain: DomainConfig, f: FieldDef, text: str, yes, no):
    """An answer typed or spoken as a sentence; None when it cannot be told. `yes` and `no` recognise those words."""
    text = text.strip()
    if f.type == "text":
        return clean(f, text)
    if f.type == "boolean":
        return True if yes(text) else False if no(text) else None
    if f.type == "integer":
        found = re.findall(r"-?\d+", text.translate(_DIGITS))
        return clean(f, int(found[0])) if len(found) == 1 else None
    low = text.lower()
    hits = [o for o in f.options if any(re.search(rf"(?<!\w){re.escape(w.lower())}(?!\w)", low)
                                       for w in {o, *(option(domain, f, o, lang) for lang in LANGS)})]
    return hits[0] if len(hits) == 1 else None
