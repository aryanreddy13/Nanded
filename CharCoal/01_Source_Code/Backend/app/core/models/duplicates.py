"""Duplicate detection (spec 5.7, plan Tasks 2.1-2.2).

Narrowing first, scoring second: candidates share the department, an H3 neighbourhood (cell + ring 1) or, with no
coordinates, the taluka, and the current or previous SLA-sized time window. Scores are FCAW `duplicate` results and
only ever produce SUGGESTIONS: linking needs a human (RULE-4); sensitive pairs raise a pattern alert to the protected
department instead of a duplicate review item.
"""
from __future__ import annotations

import hashlib
from collections.abc import Callable
from datetime import datetime, timezone
from typing import Literal

import h3
import numpy as np
from pydantic import BaseModel
from sqlalchemy import or_
from sqlmodel import Session, select

from app.core.fcaw.profiles import Profile, Tiers
from app.core.fcaw.scorer import FCAWResult, score
from app.db.models import CaseFollower, Grievance, GrievanceStatus
from app.domain.models import DomainConfig, DuplicateConfig
from app.llm.base import LLMError
from app.llm.schemas import DuplicateJudgeLLM

_EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)


def cell_for(lat: float, lon: float, res: int) -> str:
    return h3.latlng_to_cell(float(lat), float(lon), int(res))


def locality_coords(domain: DomainConfig, taluka: str | None, locality: str | None) -> tuple[float, float] | None:
    if not locality:
        return None
    t, l = (taluka or "").strip().casefold(), locality.strip().casefold()
    for loc in domain.localities:
        if loc.locality.casefold() == l and (not t or loc.taluka.casefold() == t):
            return loc.lat, loc.lon
    return None


def grievance_cell(g: Grievance, domain: DomainConfig) -> str | None:
    """GPS when present, else the locality's (synthetic) coordinates, else None (taluka fallback)."""
    res = domain.duplicates.h3_resolution
    if g.lat is not None and g.lon is not None:
        return cell_for(g.lat, g.lon, res)
    coords = locality_coords(domain, g.taluka, g.locality)
    return cell_for(*coords, res) if coords else None


def _aware(t: datetime) -> datetime:
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def time_window(submitted_at: datetime, sla_days: int) -> int:
    """Window index = whole days since epoch // max(1, sla_days)."""
    return (_aware(submitted_at) - _EPOCH).days // max(1, int(sla_days))


def _fp(*parts: object) -> str:
    return hashlib.sha256("|".join("" if p is None else str(p) for p in parts).encode("utf-8")).hexdigest()


def place_key(g: Grievance) -> str:
    return g.h3_cell or f"{(g.taluka or '').casefold()}/{(g.locality or '').casefold()}"


def same_issue_fp(category_id: str | None, cell_or_locality: str, window: int) -> str:
    return _fp("issue", category_id, cell_or_locality, window)


def same_person_fp(citizen_hmac: str | None, category_id: str | None, cell_or_locality: str, window: int) -> str | None:
    if not citizen_hmac:
        return None  # anonymous / identity-hidden reports are never collapsed
    return _fp("person", citizen_hmac, category_id, cell_or_locality, window)


def fingerprint(g: Grievance, domain: DomainConfig) -> None:
    """Fill h3_cell and both fingerprints on a grievance (before it is persisted)."""
    cat = domain.rule(g.category_id, g.taluka)
    g.h3_cell = grievance_cell(g, domain)
    if cat is None:
        g.same_issue_fp = g.same_person_fp = None
        return
    w = time_window(g.submitted_at, cat.sla_days)
    g.same_issue_fp = same_issue_fp(cat.category_id, place_key(g), w)
    g.same_person_fp = same_person_fp(g.citizen_hmac, cat.category_id, place_key(g), w)


def candidates(session: Session, g: Grievance, domain: DomainConfig) -> list[Grievance]:
    """Same department, H3 cell or ring-1 neighbour (taluka when g has no cell), window w or w-1, not closed."""
    cat = domain.rule(g.category_id, g.taluka)
    if cat is None or not g.department_id:
        return []
    w = time_window(g.submitted_at, cat.sla_days)
    q = select(Grievance).where(Grievance.department_id == g.department_id, Grievance.id != g.id,
                                Grievance.status != GrievanceStatus.CLOSED)
    if g.h3_cell:  # ring-1 neighbours, plus cell-less reports (taluka fallback, checked below)
        q = q.where(or_(Grievance.h3_cell.in_(list(h3.grid_disk(g.h3_cell, 1))), Grievance.h3_cell.is_(None)))
    out = []
    root = g.main_case_id or g.id
    for c in session.exec(q).all():
        if (c.main_case_id or c.id) == root:  # linked already
            continue
        if (not g.h3_cell or not c.h3_cell) and (c.taluka or "").casefold() != (g.taluka or "").casefold():
            continue
        if time_window(c.submitted_at, cat.sla_days) not in (w, w - 1):  # windows sized by g's own SLA
            continue
        out.append(c)
    return sorted(out, key=lambda c: c.id)


# ---------------------------------------------------------------- scoring (Task 2.2)

Outcome = Literal["suggest", "new_incident", "pattern_alert"]
JudgeFn = Callable[[Grievance, Grievance], DuplicateJudgeLLM]


class DupSuggestion(BaseModel):
    grievance_id: str
    candidate_id: str
    fcaw: FCAWResult
    judge: DuplicateJudgeLLM | None = None
    outcome: Outcome
    label: str = "recommendation"  # RULE-7: a suggestion for a human, never a link


def match_text(g: Grievance) -> str:
    """Translate-then-match: compare English renderings (plan Decision 2); fall back to the redacted text."""
    return g.english_text or g.description_redacted or ""


def semantic_signal(a: Grievance, b: Grievance, embedder) -> float:
    v = embedder.embed([match_text(a), match_text(b)], "passage")
    if not np.any(v[0]) or not np.any(v[1]):
        return 0.0  # no shared vocabulary is disagreement, never "no evidence" (place alone must not suggest)
    return float(max(0.0, min(1.0, float(v[0] @ v[1]))))


def geo_signal(a: Grievance, b: Grievance) -> float:
    if a.h3_cell and b.h3_cell:
        if a.h3_cell == b.h3_cell:
            return 1.0
        if b.h3_cell in h3.grid_ring(a.h3_cell, 1):
            return 0.6
    if (a.taluka or "").casefold() != (b.taluka or "").casefold():
        return 0.0
    if a.locality and b.locality and a.locality.casefold() == b.locality.casefold():
        return 0.4
    return 0.2


def time_signal(a: Grievance, b: Grievance, sla_days: int) -> float:
    days = abs((_aware(a.submitted_at) - _aware(b.submitted_at)).total_seconds()) / 86400
    return max(0.0, min(1.0, 1 - days / (2 * max(1, sla_days))))


def score_pair(a: Grievance, b: Grievance, embedder, profiles: dict[str, Profile], tiers: Tiers,
               domain: DomainConfig) -> FCAWResult:
    cat = domain.categories.get(a.category_id) if a.category_id else None
    sla = cat.sla_days if cat else 1
    return score("duplicate", {"semantic": semantic_signal(a, b, embedder), "geo": geo_signal(a, b),
                               "time": time_signal(a, b, sla)}, profiles, tiers)


def decide(fcaw: FCAWResult, judge: Callable[[], DuplicateJudgeLLM] | None,
           cfg: DuplicateConfig) -> tuple[Outcome, DuplicateJudgeLLM | None]:
    """>= suggest: suggest. [judge, suggest): ask the LLM judge; a 'different' verdict is a new incident, a failed
    or absent judge still suggests (a human decides, RULE-12). < judge: new incident, judge not called."""
    if fcaw.score >= cfg.suggest_threshold:
        return "suggest", None
    if fcaw.score < cfg.judge_threshold:
        return "new_incident", None
    if judge is None:
        return "suggest", None
    try:
        verdict = judge()
    except LLMError:
        return "suggest", None
    return ("suggest" if verdict.same_issue else "new_incident"), verdict


def assess(session: Session, g: Grievance, domain: DomainConfig, embedder, profiles: dict[str, Profile],
           tiers: Tiers, judge: JudgeFn | None, limit: int | None = -1) -> list[DupSuggestion]:
    """Score g against its narrowed candidates. Returns suggestions (top `limit`, default the domain's
    max_suggestions; None = all) plus pattern alerts for sensitive pairs. Never links anything (RULE-4)."""
    cfg = domain.duplicates
    out: list[DupSuggestion] = []
    for c in candidates(session, g, domain):
        fcaw = score_pair(g, c, embedder, profiles, tiers, domain)
        if g.sensitive or c.sensitive:  # RULE-1/Shield: no dup review, no LLM judge; alert the protected department
            if fcaw.score >= cfg.judge_threshold:
                out.append(DupSuggestion(grievance_id=g.id, candidate_id=c.id, fcaw=fcaw, outcome="pattern_alert"))
            continue
        outcome, verdict = decide(fcaw, (lambda c=c: judge(g, c)) if judge else None, cfg)
        if outcome == "suggest":
            out.append(DupSuggestion(grievance_id=g.id, candidate_id=c.id, fcaw=fcaw, judge=verdict, outcome=outcome))
    sugg = sorted((o for o in out if o.outcome == "suggest"), key=lambda o: (-o.fcaw.score, o.candidate_id))
    n = cfg.max_suggestions if limit == -1 else limit
    alerts = [o for o in out if o.outcome == "pattern_alert"]
    return (sugg if n is None else sugg[:n]) + alerts


def issue_fps(g: Grievance, domain: DomainConfig | None) -> list[str]:
    """Same-issue fingerprints for g's window and the previous one, so a report just after a window boundary still
    counts citizens who reported just before it. Without the domain, only g's stored fingerprint."""
    cat = domain.categories.get(g.category_id) if domain and g.category_id else None
    if cat is None:
        return [g.same_issue_fp] if g.same_issue_fp else []
    w = time_window(g.submitted_at, cat.sla_days)
    return [same_issue_fp(cat.category_id, place_key(g), x) for x in (w, w - 1)]


def distinct_citizens(session: Session, g: Grievance, domain: DomainConfig | None = None) -> int:
    """RULE-10: distinct citizen HMACs reporting this issue (same issue fingerprint in this or the previous window,
    or same incident), not raw submission count. Anonymous reports cannot be told apart, so only g itself counts."""
    hmacs: set[str] = set()
    conds = []
    fps = issue_fps(g, domain)
    if fps:
        conds.append(Grievance.same_issue_fp.in_(fps))
    if g.incident_id:
        conds.append(Grievance.incident_id == g.incident_id)
    if conds:
        for h in session.exec(select(Grievance.citizen_hmac).where(or_(*conds))).all():
            if h:
                hmacs.add(h)
    if g.citizen_hmac:
        hmacs.add(g.citizen_hmac)
    joined = set(session.exec(select(CaseFollower.citizen_hmac).where(CaseFollower.grievance_id == g.id)))
    return max(1, len(hmacs | joined) + (1 if joined and not g.citizen_hmac else 0))
