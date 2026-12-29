"""Closure Verification (spec 5.8, plan Task 3.4).

Deterministic checks on an officer's closure report plus one structured LLM consistency check, turned into the
FCAW `closure_risk` signals. Signals are risk-oriented: 1.0 = suspicious. Everything here is a recommendation
(RULE-7); the policy engine decides what happens (RULE-1, RULE-12, RULE-CLOSE-*)."""
from __future__ import annotations

import math
from datetime import datetime, timezone

from pydantic import BaseModel
from sqlmodel import Session, select

from app.core.models.duplicates import locality_coords, match_text
from app.db.models import Evidence, Grievance, GrievanceStatus, HistoricalCase, StatusEvent
from app.domain.models import ClosureConfig, DomainConfig
from app.llm.base import LLMError
from app.llm.schemas import ClosureConsistencyLLM
from app.privacy.redact import redact
from app.vision.closure import PhotoCheck

CONSISTENCY_SYSTEM = ("You check an officer's closure note against a citizen grievance (personal data redacted). "
                      "addresses_complaint: the note describes work that fixes THIS problem. paperwork_only: the "
                      "note only forwards, refers, files or promises action. Reply in the JSON schema.")
HARD_FLAGS = ("no_evidence", "reused_evidence", "geo_mismatch", "paperwork_only", "not_consistent",
              "photo_shows_problem")


class ClosureChecks(BaseModel):
    evidence_present: bool
    timestamps_ok: bool
    geo_ok: bool | None          # None: no GPS on the evidence or no coordinates for the complaint
    geo_km: float | None
    consistent: bool | None      # None: LLM failed or not asked (sensitive)
    llm_failed: bool
    llm_confidence: float | None
    paperwork_only: bool
    reused: list[dict]
    speed_ratio: float | None    # days open / category median days
    red_flags: list[str]
    photo: PhotoCheck | None = None  # None: photo checks are off, or the case is sensitive
    label: str = "recommendation"


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * 6371.0088 * math.asin(math.sqrt(a))


def _aware(t: datetime) -> datetime:
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def complaint_area(g: Grievance, domain: DomainConfig) -> tuple[float, float, float] | None:
    """(lat, lon, tolerance_km) of the complaint: GPS or the locality with the configured tolerance; with only a
    taluka, its centroid with a tolerance of the taluka's extent plus the configured tolerance."""
    tol = domain.closure.geo_tolerance_km
    if g.lat is not None and g.lon is not None:
        return g.lat, g.lon, tol
    here = locality_coords(domain, g.taluka, g.locality)
    if here:
        return here[0], here[1], tol
    locs = [l for l in domain.localities if l.taluka.casefold() == (g.taluka or "").casefold()]
    if not locs:
        return None
    lat, lon = sum(l.lat for l in locs) / len(locs), sum(l.lon for l in locs) / len(locs)
    return lat, lon, max(haversine_km(lat, lon, l.lat, l.lon) for l in locs) + tol


def paperwork_phrase(text: str, cfg: ClosureConfig) -> str | None:
    t = (text or "").casefold()
    return next((p for p in cfg.paperwork_phrases if p.casefold() in t), None)


def check_closure(g: Grievance, action_text: str, evidence: list[Evidence], *, llm, domain: DomainConfig,
                  now: datetime, median_days: float | None, reused: list[dict],
                  photo: PhotoCheck | None = None, evidence_mode: str | None = None, before: int = 0) -> ClosureChecks:
    """`evidence_mode` comes from the policy in force: officer_note asks for a work note, before_after for a pair of
    photos (`before`: how many the citizen sent; the officer may add one instead)."""
    cfg = domain.closure
    now, sub = _aware(now), _aware(g.submitted_at)
    stamps = [_aware(e.taken_at) for e in evidence if e.taken_at]
    timestamps_ok = all(sub <= t <= now for t in stamps)
    area = complaint_area(g, domain)
    dists = [haversine_km(e.lat, e.lon, area[0], area[1]) for e in evidence
             if area and e.lat is not None and e.lon is not None]
    geo_km = max(dists) if dists else None
    geo_ok = None if geo_km is None else geo_km <= area[2]
    paperwork = paperwork_phrase(action_text, cfg) is not None

    consistent, llm_failed, conf = None, False, None
    if not g.sensitive and llm is not None:  # sensitive text never goes to the LLM; a human verifies anyway (RULE-1)
        try:
            v = llm.structured(CONSISTENCY_SYSTEM, f"Grievance: {match_text(g)}\nClosure note: {redact(action_text).text}",
                               ClosureConsistencyLLM)
            consistent, conf = v.addresses_complaint, v.confidence
            paperwork = paperwork or v.paperwork_only
        except LLMError:
            llm_failed = True

    days_open = max(0.0, (now - sub).total_seconds() / 86400)
    speed = days_open / median_days if median_days and median_days > 0 else None
    flags = [f for f, bad in (("no_evidence", not evidence and evidence_mode != "officer_note"),
                              ("no_before_photo", evidence_mode == "before_after" and len(evidence) == 1 and not before), ("reused_evidence", bool(reused)),
                              ("geo_mismatch", geo_ok is False), ("bad_timestamps", not timestamps_ok),
                              ("paperwork_only", paperwork), ("not_consistent", consistent is False),
                              ("photo_shows_problem", bool(photo and photo.still_shows)),
                              ("photo_check_failed", bool(photo and photo.failed))) if bad]
    return ClosureChecks(evidence_present=bool(evidence), timestamps_ok=timestamps_ok, geo_ok=geo_ok,
                         geo_km=None if geo_km is None else round(geo_km, 2), consistent=consistent,
                         llm_failed=llm_failed, llm_confidence=conf, paperwork_only=paperwork, reused=reused,
                         speed_ratio=None if speed is None else round(speed, 4), red_flags=flags,
                         photo=photo)


def closure_signals(c: ClosureChecks, reliability: float, citizen_signal: float, cfg: ClosureConfig) -> dict[str, float]:
    """FCAW closure_risk inputs, each in [0, 1] with 1 = risky."""
    if any(f in c.red_flags for f in HARD_FLAGS):
        evidence = 1.0
    elif c.llm_failed or not c.timestamps_ok or (c.consistent is None and c.evidence_present):
        evidence = 0.5
    else:
        evidence = 0.0
    geo_time = 1.0 if ("geo_mismatch" in c.red_flags or not c.timestamps_ok) else 0.0
    if c.speed_ratio is None:
        speed = 0.5
    else:
        f = cfg.fast_closure_fraction
        speed = 1.0 if c.speed_ratio <= f else 0.0 if c.speed_ratio >= 1 else (1 - c.speed_ratio) / (1 - f)
    return {"evidence_match": evidence, "citizen_signal": max(0.0, min(1.0, citizen_signal)),
            "geo_time_consistency": geo_time, "officer_reliability": max(0.0, min(1.0, 1 - reliability)),
            "closure_speed_vs_norm": round(speed, 4)}


def citizen_signal(session: Session, g: Grievance, cfg: ClosureConfig) -> float:
    """1.0 if this grievance was already disputed; else the 'Not satisfied' share of closed history cases with
    feedback in the same category and locality (category-wide when the locality has too few)."""
    disputed = session.exec(select(StatusEvent).where(StatusEvent.grievance_id == g.id,
                                                      StatusEvent.to_status == GrievanceStatus.REOPENED)).first()
    if disputed:
        return 1.0
    rated = ("Satisfied", "Partially satisfied", "Not satisfied")
    q = select(HistoricalCase.citizen_feedback, HistoricalCase.broad_location_locality).where(
        HistoricalCase.category_id == g.category_id, HistoricalCase.citizen_feedback.in_(rated))
    rows = session.exec(q).all()
    local = [f for f, loc in rows if (loc or "").casefold() == (g.locality or "").casefold()]
    pool = local if len(local) >= cfg.min_feedback_cases else [f for f, _ in rows]
    if len(pool) < cfg.min_feedback_cases:
        return 0.0
    return sum(1 for f in pool if f == "Not satisfied") / len(pool)
