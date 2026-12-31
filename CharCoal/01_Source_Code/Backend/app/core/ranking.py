"""Which department gets a new complaint: all departments with a score and its reasons, best first. A recommendation
(RULE-7) that the receiving department checks by accepting or transferring the case.

The Category Master decides which department owns a kind of problem (RULE-2). When the citizen confirmed the category, its
department stands first and the others are shown for comparison; otherwise the best score counts. The weights (one profile
for each group of kinds of problem, with a version) and the minimum come from `assignment` in config/<domain>/domain.yaml."""
from collections import defaultdict
from collections.abc import Iterable

from pydantic import BaseModel

from app.core.lifecycle import account_of
from app.core.models.case_memory import Precedent
from app.core.relevance import asset_signal
from app.db.models import Grievance
from app.domain.models import Department, DomainConfig

SHOWN = 3


class Guess(BaseModel):
    """What the AI thought the complaint is about."""
    category_id: str
    confidence: float
    first: bool = True  # its own choice; False: one of the others it thought possible


class Ranked(BaseModel):
    department_id: str
    department_name: str
    category_id: str
    work: str
    score: float
    parts: dict[str, float]
    reasons: list[str]
    profile: str = "default"  # which weights counted, and in which version
    weights_version: int = 1
    weights: dict[str, float] = {}
    own: bool = False  # the department of the category the citizen confirmed


def _may_act(dep: Department, taluka: str | None) -> bool:
    """Authority in the place is a condition, not a preference."""
    return not taluka or taluka == "UNVERIFIED" or taluka in dep.jurisdiction_talukas


def rank(domain: DomainConfig, g: Grievance, guesses: Iterable[Guess] = (), precedents: Iterable[Precedent] = (), floor: float = 0.0,
         load: dict[str, float] | None = None) -> list[Ranked]:
    """Every department that may act in the place once, with the kind of work it scores best for (0 to 100). Departments
    nothing speaks for have the score 0. `load`: open cases of a department as a share of what it can do."""
    cfg, text = domain.assignment, f"{g.english_text or ''}\n{g.description_redacted}"
    named: dict[str, float] = {}
    for x in guesses:
        named[x.category_id] = max(named.get(x.category_id, 0.0), min(1.0, max(0.0, x.confidence)) * (1.0 if x.first else cfg.other_category))
    if g.category_id:
        named[g.category_id] = 1.0  # confirmed by the citizen, or given by a person
    past: dict[str, float] = defaultdict(float)
    near: dict[str, float] = defaultdict(float)
    for p in precedents:
        if p.similarity >= floor and p.category_id in domain.categories:
            past[p.category_id] += p.similarity
            near[p.category_id] = max(near[p.category_id], min(1.0, p.similarity))
    total, best = sum(past.values()), {}
    for cid in sorted(domain.categories):
        cat = domain.rule(cid, g.taluka)
        dep = domain.departments.get(cat.responsible_department_id) if cat else None
        if dep is None or account_of(domain, dep.department_id) is None or not _may_act(dep, g.taluka):
            continue
        signals = {"category": named.get(cid, 0.0), "asset": asset_signal(domain, cid, text), "history": near[cid] * past[cid] / total if cid in past else 0.0}  # one case that is hardly similar says little
        speaks = any(signals.values())
        signals["workload"] = max(0.0, 1.0 - (load or {}).get(dep.department_id, 0.0)) if speaks else 0.0
        weights = cfg.weights_for(cid)
        parts = {k: round(100 * getattr(weights, k) * v, 1) for k, v in signals.items()}
        work = cat.subcategory or cat.category
        why = []
        if signals["category"]:
            why.append(f"the citizen confirmed {work}" if cid == g.category_id else f"the AI thought of {work} ({signals['category']:.0%})")
        if signals["asset"]:
            why.append("the text names something this department looks after")
        if signals["history"]:
            why.append(f"{past[cid] / total:.0%} of the similar earlier cases")
        row = Ranked(department_id=dep.department_id, department_name=dep.department_name, category_id=cid, work=work, score=round(sum(parts.values()), 1),
                     parts=parts, reasons=why, own=cid == g.category_id, profile=cfg.profile_of(cid), weights_version=cfg.version, weights=weights.model_dump())
        old = best.get(dep.department_id)
        if old is None or (row.own, row.score) > (old.own, old.score):
            best[dep.department_id] = row
    for dep in domain.departments.values():  # such as a control room, which owns no kind of problem
        if _may_act(dep, g.taluka):
            best.setdefault(dep.department_id, Ranked(department_id=dep.department_id, department_name=dep.department_name, category_id="", work="", score=0.0, parts={}, reasons=[]))
    return sorted(best.values(), key=lambda r: (not r.own, -r.score, r.department_id))


def winner(domain: DomainConfig, ranked: list[Ranked]) -> Ranked | None:
    top = ranked[0] if ranked else None
    return top if top and (top.own or top.score >= domain.assignment.min_score) else None


def shown(ranked: list[Ranked]) -> list[dict]:
    """For the ledger, the department and the supervisor: the best few, without those nothing speaks for."""
    return [{**r.model_dump(exclude={"own"}), "label": "recommendation"} for r in ranked[:SHOWN] if r.score > 0]


def in_words(rows: list[dict]) -> str:
    return "; ".join(f"{n}. {r['department_id']} {r['score']:.0f}/100 ({', '.join(r['reasons'])})" for n, r in enumerate(rows, 1)) or "no department scored"
