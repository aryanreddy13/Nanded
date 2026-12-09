"""Auditor (spec 5.6): an independent second pass over category, department, priority and
sensitivity, with calibrated (conformal) confidence. Disagreement or low confidence -> review queue."""
import json
from pathlib import Path

from pydantic import BaseModel

from app.core.fcaw.profiles import Profile, Tiers
from app.core.fcaw.scorer import FCAWResult, score
from app.core.models.case_memory import Precedent
from app.core.routing import RouteResult
from app.domain.models import Category, DomainConfig, Priority
from app.llm.base import LLMError, LLMProvider
from app.llm.schemas import AuditLLM

_ORDER = list(Priority)


class ConformalCalibrator:
    """confidence(raw) = share of correctly-routed calibration cases whose nonconformity (1 - score)
    is at least as large as this case's. Monotone in raw; identity when uncalibrated."""

    def __init__(self, nonconformity: list[float] | None = None):
        self._nc = sorted(nonconformity or [])

    @classmethod
    def fit(cls, scores: list[float], correct: list[bool], alpha: float = 0.1) -> "ConformalCalibrator":
        return cls([1.0 - s for s, ok in zip(scores, correct) if ok])

    def confidence(self, raw: float) -> float:
        if not self._nc:
            return float(raw)
        nc = 1.0 - raw
        at_least = sum(1 for v in self._nc if v >= nc)
        return (at_least + 1) / (len(self._nc) + 1) if at_least else 0.0

    def save(self, path: Path) -> None:
        Path(path).write_text(json.dumps({"nonconformity": self._nc}), encoding="utf-8")

    @classmethod
    def load(cls, path: Path) -> "ConformalCalibrator":
        p = Path(path)
        return cls(json.loads(p.read_text(encoding="utf-8"))["nonconformity"]) if p.exists() else cls()


class AuditResult(BaseModel):
    agree: bool
    disagreements: list[str]
    confidence: float
    needs_review: bool
    reason: str
    llm_failed: bool
    routing_fcaw: FCAWResult
    reasoning_summary: str = ""
    label: str = "recommendation"


def precedent_agreement(precedents: list[Precedent], department_id: str) -> float:
    return sum(p.department_id == department_id for p in precedents) / len(precedents) if precedents else 0.0


def _prompt(domain: DomainConfig) -> str:
    cats = "\n".join(f"{c.category_id}: {c.category} / {c.subcategory} -> {c.responsible_department_id}"
                     f" (default {c.default_priority.value}{', SENSITIVE' if c.sensitive else ''})"
                     for c in domain.categories.values())
    return ("You independently audit how a grievance was classified. Pick category_id, department_id and priority "
            f"from this table only:\n{cats}\nSet sensitive=true for safety, harassment, child protection, threats or "
            "confidential medical matters. reasoning_summary: one short factual sentence; no chain-of-thought.")


def audit(*, text: str, category: Category, route: RouteResult, classifier_conf: float, precedents: list[Precedent],
          llm: LLMProvider, calibrator: ConformalCalibrator, domain: DomainConfig, profiles: dict[str, Profile],
          tiers: Tiers) -> AuditResult:
    disagreements: list[str] = []
    llm_failed = False
    summary = ""
    try:
        out = llm.structured(_prompt(domain), text, AuditLLM)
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

    fcaw = score("routing_confidence", {
        "classifier_conf": classifier_conf,
        "auditor_agreement": auditor_agreement,
        "precedent_agreement": precedent_agreement(precedents, route.department_id),
    }, profiles, tiers)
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
    return AuditResult(agree=not disagreements and not llm_failed, disagreements=disagreements, confidence=confidence,
                       needs_review=needs_review, reason=reason, llm_failed=llm_failed, routing_fcaw=fcaw,
                       reasoning_summary=summary)
