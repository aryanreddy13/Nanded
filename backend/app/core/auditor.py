"""Auditor (spec 5.6): an independent second pass over category, department, priority and
sensitivity, with calibrated (conformal) confidence. Disagreement or low confidence -> review queue."""
import json
import logging
from pathlib import Path

from pydantic import BaseModel

from app.core.fcaw.profiles import Profile, Tiers
from app.core.fcaw.scorer import FCAWResult, score
from app.core.models.case_memory import Precedent
from app.core.routing import RouteResult
from app.domain.models import Category, DomainConfig, Priority
from app.llm.base import LLMError, LLMProvider
from app.llm.schemas import AuditLLM
from app.security.detector import PROMPT_GUARD_CLAUSE, wrap_untrusted

_ORDER = list(Priority)
log = logging.getLogger(__name__)


MIN_CALIBRATION_ITEMS = 50


class ConformalCalibrator:
    """Calibration can only LOWER confidence, never raise it (RULE-12: doubt goes to a human).

    confidence(raw) = min(raw, 1 - p_wrong(raw)), where p_wrong(raw) = (#labelled wrong routes scoring >= raw + 1)
    / (n_wrong + 1) is the conformal p-value of "a known-wrong route would score at least this high". A score that
    wrong routes routinely reach is pulled down towards review; a score above every wrong route keeps its raw value.

    Applied only when the training set had BOTH correct and wrong routes and >= 50 items; otherwise the raw score
    is used unchanged ("calibration: skipped (degenerate)"). A one-class fit measures nothing about failure."""

    def __init__(self, nonconformity: list[float] | None = None, n_correct: int = 0, n_wrong: int = 0,
                 wrong_scores: list[float] | None = None):
        self._nc = sorted(nonconformity or [])
        self._wrong = sorted(wrong_scores or [])
        self.n_correct, self.n_wrong = n_correct, n_wrong

    @classmethod
    def fit(cls, scores: list[float], correct: list[bool], alpha: float = 0.1) -> "ConformalCalibrator":
        ok = [bool(c) for c in correct]
        return cls([1.0 - s for s, c in zip(scores, ok) if c], n_correct=sum(ok), n_wrong=len(ok) - sum(ok),
                   wrong_scores=[s for s, c in zip(scores, ok) if not c])

    @property
    def applies(self) -> bool:
        return bool(self._nc) and bool(self._wrong) and self.n_correct > 0 and self.n_wrong > 0 and             self.n_correct + self.n_wrong >= MIN_CALIBRATION_ITEMS

    @property
    def status(self) -> str:
        if self.applies:
            return "applied"
        return "skipped (degenerate)" if (self._nc or self.n_correct or self.n_wrong) else "none"

    def confidence(self, raw: float) -> float:
        raw = float(raw)
        if not self.applies:
            return raw
        reached = sum(1 for w in self._wrong if w >= raw)
        return min(raw, 1.0 - (reached + 1) / (len(self._wrong) + 1))

    def save(self, path: Path) -> None:
        Path(path).write_text(json.dumps({"nonconformity": self._nc, "wrong_scores": self._wrong,
                                          "n_correct": self.n_correct, "n_wrong": self.n_wrong}), encoding="utf-8")

    @classmethod
    def load(cls, path: Path) -> "ConformalCalibrator":
        p = Path(path)
        if not p.exists():
            return cls()
        raw = json.loads(p.read_text(encoding="utf-8"))
        cal = cls(raw.get("nonconformity"), raw.get("n_correct", 0), raw.get("n_wrong", 0), raw.get("wrong_scores"))
        if not cal.applies:
            log.warning("calibration: skipped (degenerate) - %s has %d correct / %d wrong routes (need both, >= %d)",
                        p.name, cal.n_correct, cal.n_wrong, MIN_CALIBRATION_ITEMS)
        return cal


class RoutingSample(BaseModel):
    """One calibration example: a complaint text, the department a router proposed, and whether that was right."""
    text: str
    proposed_department_id: str
    correct: bool


def routing_samples(memory, samples: list[RoutingSample], profiles: dict[str, Profile], tiers: Tiers,
                    k: int = 5) -> tuple[list[float], list[bool]]:
    """Offline proxy of the runtime routing_confidence for each sample: classifier_conf = top precedent similarity,
    auditor_agreement = precedent_agreement = share of the top-k precedents in the *proposed* department.
    Labelled wrong routes give the conformal calibrator its failure class (plan Decision 5)."""
    scores, correct = [], []
    for s in samples:
        hits = memory.similar(s.text, k=k)
        if not hits:
            continue
        agreement = sum(1 for h in hits if h.department_id == s.proposed_department_id) / len(hits)
        raw = score("routing_confidence", {"classifier_conf": max(0.0, hits[0].similarity),
                                           "auditor_agreement": agreement, "precedent_agreement": agreement},
                    profiles, tiers).score
        scores.append(raw)
        correct.append(s.correct)
    return scores, correct


class AuditResult(BaseModel):
    agree: bool
    disagreements: list[str]
    confidence: float
    needs_review: bool
    reason: str
    llm_failed: bool
    routing_fcaw: FCAWResult
    reasoning_summary: str = ""
    calibration: str = "none"
    label: str = "recommendation"


def precedent_agreement(precedents: list[Precedent], department_id: str) -> float:
    return sum(p.department_id == department_id for p in precedents) / len(precedents) if precedents else 0.0


def _prompt(domain: DomainConfig, taluka: str | None = None) -> str:
    here = [domain.rule(c, taluka) for c in domain.categories]
    cats = "\n".join(f"{c.category_id}: {c.category} / {c.subcategory} -> {c.responsible_department_id}"
                     f" (default {c.default_priority.value}{', SENSITIVE' if c.sensitive else ''})"
                     for c in here)
    return ("You independently audit how a grievance was classified. Pick category_id, department_id and priority "
            f"from this table only:\n{cats}\nSet sensitive=true for safety, harassment, child protection, threats or "
            "confidential medical matters. reasoning_summary: one short factual sentence; no chain-of-thought."
            + PROMPT_GUARD_CLAUSE)


def audit(*, text: str, category: Category, route: RouteResult, classifier_conf: float, precedents: list[Precedent],
          llm: LLMProvider, calibrator: ConformalCalibrator, domain: DomainConfig, profiles: dict[str, Profile],
          tiers: Tiers, similarity_floor: float | None = None, taluka: str | None = None) -> AuditResult:
    disagreements: list[str] = []
    llm_failed = False
    summary = ""
    try:
        out = llm.structured(_prompt(domain, taluka), wrap_untrusted("COMPLAINT_TEXT", text), AuditLLM)
        summary = out.reasoning_summary
        if out.category_id != category.category_id:
            disagreements.append("category")
        if out.department_id != route.department_id:
            disagreements.append("department")
        if abs(_ORDER.index(out.priority) - _ORDER.index(route.priority)) >= 2:
            disagreements.append("priority")
        if out.sensitive != category.sensitive:
            disagreements.append("sensitivity")
        auditor_agreement = out.confidence if not disagreements else 0.0
    except LLMError:
        llm_failed = True
        auditor_agreement = 0.0

    floor = domain.precedent_similarity_floor if similarity_floor is None else similarity_floor
    relevant = [p for p in precedents if p.similarity >= floor]
    signals = {"classifier_conf": classifier_conf, "auditor_agreement": auditor_agreement}
    if relevant:
        # A policy may have moved the category to another department since: an older case of the same category agrees.
        moved = domain.policy_version > 1
        agree = sum(p.department_id == route.department_id or (moved and p.category_id == category.category_id) for p in relevant)
        signals["precedent_agreement"] = agree / len(relevant)
        evidence = (f"precedents: {agree}/{len(relevant)} "
                    f"relevant point to {route.department_id}")
    else:
        top = max((p.similarity for p in precedents), default=0.0)
        evidence = f"no relevant precedent (top similarity {top:.2f} < {floor}): precedent signal dropped"
    fcaw = score("routing_confidence", signals, profiles, tiers, missing=() if relevant else ("precedent_agreement",))
    confidence = calibrator.confidence(fcaw.score)
    needs_review = llm_failed or bool(disagreements) or confidence < domain.min_confidence
    if llm_failed:
        reason = "auditor LLM unavailable: human review (RULE-12)"
    elif disagreements:
        reason = "auditor disagrees on " + ", ".join(disagreements)
    elif needs_review:
        reason = f"confidence {confidence:.2f} below {domain.min_confidence}"
    else:
        reason = f"auditor agrees; confidence {confidence:.2f}"
    reason += f"; {evidence}; raw {fcaw.score:.2f}; calibration: {calibrator.status}"
    return AuditResult(agree=not disagreements and not llm_failed, disagreements=disagreements, confidence=confidence,
                       needs_review=needs_review, reason=reason, llm_failed=llm_failed, routing_fcaw=fcaw,
                       reasoning_summary=summary, calibration=calibrator.status)
