"""Which departments a complaint concerns (Extension 03): a weighted, explained score per department. Weights, words and
the usual order of work come from config/<domain>/department_tasks.yaml. A recommendation: a supervisor makes the plan."""
import re

from sqlmodel import Session, func, select

from app.db.models import Grievance, HistoricalCase
from app.domain.models import DomainConfig, TaskConfig

_LATIN = re.compile(r"[a-z]")


def _find(word: str, text: str) -> list[re.Match]:
    """English words whole (or with a plural s); Marathi and Hindi words also with an ending, which carries the case."""
    word = word.casefold()
    return list(re.finditer(rf"\b{re.escape(word)}s?\b" if _LATIN.search(word) else re.escape(word), text))


def named(word: str, text: str) -> bool:
    return bool(_find(word, text))


def _asset(text: str, assets: tuple[str, ...], cfg: TaskConfig) -> float:
    """1: something this department looks after is described as damaged; less when it is only named, as a landmark is."""
    best = 0.0
    for sentence in re.split(r"[.!?;\n।]+", text.casefold()):
        damaged = any(_find(w, sentence) for w in cfg.damage_words)
        for hit in (m for a in assets for m in _find(a, sentence)):
            before, after = " ".join(sentence[:hit.start()].split()[-3:]), " ".join(sentence[hit.end():].split(" ")[:3])
            landmark = any(_find(w, before if _LATIN.search(w) else after) for w in cfg.place_words) and not any(_find(w, before) for w in cfg.damage_words)
            best = max(best, 1.0 if damaged and not landmark else cfg.named_only)
    return best


def asset_signal(domain: DomainConfig, category_id: str, text: str) -> float:
    """How clearly the text names something the department of this kind of work looks after."""
    cfg = domain.tasks
    return _asset(text, cfg.work[category_id].assets, cfg) if category_id in cfg.work else 0.0


def suggest(session: Session, domain: DomainConfig, g: Grievance) -> list[dict]:
    """The departments worth a task, most relevant first; the case's own department always comes first. Nothing is
    suggested for a confidential case: people read those (RULE-1)."""
    cfg, own = domain.tasks, domain.rule(g.category_id, g.taluka)
    if own is None or g.sensitive or g.identity_hiding:
        return []
    text = f"{g.english_text or ''}\n{g.description_redacted}"
    share: dict[str, dict[str, int]] = {}
    for cat, dep, n in session.exec(select(HistoricalCase.category_id, HistoricalCase.department_id, func.count()).group_by(
            HistoricalCase.category_id, HistoricalCase.department_id)):
        share.setdefault(cat, {})[dep] = n
    best: dict[str, dict] = {}
    for work in dict.fromkeys((own.category_id, *cfg.work)):
        cat = domain.rule(work, g.taluka)
        if cat is None or cat.sensitive:
            continue
        dep = domain.departments[cat.responsible_department_id]
        past, there = share.get(work, {}), not g.taluka or g.taluka in dep.jurisdiction_talukas
        signals = {"category": 1.0 if work == own.category_id else 0.0,
                   "asset": asset_signal(domain, work, text),
                   "authority": 1.0 if there else 0.0,
                   "history": past.get(dep.department_id, 0) / sum(past.values()) if past else 0.0}
        parts = {k: round(getattr(cfg.weights, k) * v, 4) for k, v in signals.items()}
        row = {"department_id": dep.department_id, "department_name": dep.department_name, "category_id": work, "work": cat.subcategory or cat.category,
               "score": round(sum(parts.values()), 3), "parts": parts, "sla_days": cat.sla_days, "primary": work == own.category_id}
        named = row["primary"] or signals["asset"] > 0
        if named and (row["primary"] or row["score"] >= cfg.min_score) and row["score"] > best.get(row["department_id"], {"score": -1})["score"]:
            best[row["department_id"]] = row
    rows = sorted(best.values(), key=lambda r: (not r["primary"], -r["score"], r["department_id"]))[:cfg.max_departments]
    chosen = {r["category_id"] for r in rows}
    return [{**r, "after": [a for a in (cfg.work[r["category_id"]].after if r["category_id"] in cfg.work else ()) if a in chosen]} for r in rows]
