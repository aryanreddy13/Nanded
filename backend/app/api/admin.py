from datetime import datetime, timedelta, timezone
from dataclasses import asdict
import json
import re
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlmodel import Session, select

from app.api.deps import get_domain, get_session, require_user
from app.db.seed import needs_reseed, seed_domain
from app.domain.loader import DomainConfigError, load_domain
from app.domain.models import DomainConfig
from app.ledger.chain import append
from app.ledger.records import HumanRecord
from app.privacy.redact import allowlist_from_domain, set_place_allowlist

router = APIRouter(prefix="/api/admin", tags=["admin"])


@router.post("/config/switch")
def switch_domain(
    domain: str, request: Request, user: str = Depends(require_user), session: Session = Depends(get_session)
) -> dict:
    settings = request.app.state.settings
    try:
        new_domain = load_domain(domain, settings.repo_root)
    except DomainConfigError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    prev_domain = request.app.state.domain.name
    if prev_domain != new_domain.name or needs_reseed(session, new_domain):
        seed_domain(session, new_domain)
    request.app.state.domain = new_domain
    from app.main import load_decision_core

    load_decision_core(request.app.state, settings, request.app.state.engine)
    set_place_allowlist(allowlist_from_domain(new_domain))
    append(session, HumanRecord(actor="HUMAN", user_id=user, timestamp=datetime.now(timezone.utc),
                                tool="config_switch", record_id=f"domain:{domain}", decision="SWITCH_DOMAIN"))
    return {"domain": new_domain.name, "categories": len(new_domain.categories)}


class TickIn(BaseModel):
    advance_hours: float | None = Field(default=None, ge=0, le=24 * 60)


@router.post("/watchdog/tick")
def watchdog_tick(request: Request, body: TickIn | None = None, user: str = Depends(require_user),
                  session: Session = Depends(get_session)) -> dict:
    """Run one SLA watchdog pass now. `advance_hours` moves the demo clock forward first (DEMO_MODE only)."""
    from app.jobs.scheduler import tick_once

    st = request.app.state
    before = st.clock.now()
    if body and body.advance_hours:
        if not st.settings.demo_mode or not hasattr(st.clock, "advance"):
            raise HTTPException(403, "time travel is a DEMO_MODE feature")
        st.clock.advance(timedelta(hours=body.advance_hours))
    report = tick_once(request.app)
    append(session, HumanRecord(actor="HUMAN", user_id=user, timestamp=datetime.now(timezone.utc), tool="watchdog",
                                record_id="watchdog", decision="WATCHDOG_TICK",
                                note=f"advance_hours={body.advance_hours if body else None}"))
    session.commit()
    return {**asdict(report), "clock_before": before, "clock": st.clock.now()}


def _parse_calibration_md(path) -> list[dict]:
    if not path.exists():
        return []
    text = path.read_text(encoding="utf-8")
    rows = []
    # Match summary table rows: | fn | train / test | positives | auc0 -> auc1 | brier0 -> brier1 |
    for line in text.splitlines():
        m = re.match(
            r"^\|\s*([a-z_]+)\s*\|\s*([^|]+)\|\s*(\d+)\s*\|\s*([0-9.]+)\s*(?:→|->)\s*([0-9.]+)\s*\|\s*([0-9.]+)\s*(?:→|->)\s*([0-9.]+)\s*\|",
            line.strip(),
        )
        if m:
            fn, split, pos, a0, a1, b0, b1 = m.groups()
            rejected = f"## {fn}" in text and "rejected" in text.split(f"## {fn}", 1)[1].split("## ", 1)[0].lower()
            rows.append({
                "function": fn, "train_test": split.strip(), "positives": int(pos),
                "auc_before": float(a0), "auc_after": float(a1),
                "brier_before": float(b0), "brier_after": float(b1),
                "status": "rejected" if rejected else "adopted",
            })
    return rows


@router.get("/fcaw/overview")
def fcaw_overview(request: Request, domain: DomainConfig = Depends(get_domain)) -> dict:
    """Config-driven FCAW profiles (illustrative + calibrated) and calibration metrics for the showcase page."""
    from app.core.fcaw.profiles import load_profiles

    settings = request.app.state.settings
    ill_path = settings.repo_root / "config" / "fcaw_profiles.yaml"
    cal_path = settings.repo_root / "config" / "fcaw_profiles.calibrated.yaml"
    ill_p, tiers = load_profiles(ill_path)
    cal_p, cal_tiers = load_profiles(cal_path) if cal_path.exists() else (ill_p, tiers)
    aud_path = settings.repo_root / "config" / domain.name / "auditor_calibration.json"
    aud_cal = None
    if aud_path.exists():
        raw = json.loads(aud_path.read_text(encoding="utf-8"))
        aud_cal = {"n_correct": raw.get("n_correct", 0), "n_wrong": raw.get("n_wrong", 0)}
    return {
        "formula": "S_f = sum(w_{f,i} * x_i), sum(w_{f,i}) = 1",
        "tiers": tiers.model_dump(),
        "active_profile": settings.fcaw_profile_path,
        "functions": list(ill_p.keys()),
        "illustrative": {k: p.weights for k, p in ill_p.items()},
        "calibrated": {k: p.weights for k, p in cal_p.items()},
        "calibration_metrics": _parse_calibration_md(settings.repo_root / "docs" / "metrics" / "calibration.md"),
        "auditor_calibration": aud_cal,
        "label": "recommendation",
    }


@router.get("/fcaw/case/{gid}")
def fcaw_case_detail(gid: str, request: Request, profile: Literal["illustrative", "calibrated"] = "illustrative",
                     session: Session = Depends(get_session), domain: DomainConfig = Depends(get_domain)) -> dict:
    """Full shared signal cache and 6-function FCAW breakdown for a case (internal signals withheld per RULE-8)."""
    from app.core.fcaw.profiles import load_profiles
    from app.core.fcaw.scorer import score
    from app.core.fcaw.signals import INTERNAL_SIGNALS, SignalCache, public_fcaw
    from app.db.models import Grievance, ReviewItem

    g = session.get(Grievance, gid)
    if g is None:
        raise HTTPException(404, "grievance not found")
    st = request.app.state
    settings = st.settings
    path = settings.repo_root / ("config/fcaw_profiles.calibrated.yaml" if profile == "calibrated" else "config/fcaw_profiles.yaml")
    profiles, tiers = load_profiles(path) if path.exists() else (st.profiles, st.tiers)
    now = st.clock.now() if hasattr(st, "clock") else None
    cache = SignalCache(session, domain, profiles, tiers, delay_model=getattr(st, "delay_model", None),
                        embedder=getattr(getattr(st, "case_memory", None), "embedder", None), now=now)

    fns: dict[str, dict] = {}
    for fn in ("priority", "delay_risk", "routing_confidence", "closure_risk", "root_cause"):
        res = cache.score_case(fn, g.id)
        if res is not None:
            fns[fn] = public_fcaw(res)
        else:
            w = {k: v for k, v in profiles[fn].weights.items() if k not in INTERNAL_SIGNALS}
            hidden = sum(1 for k in profiles[fn].weights if k in INTERNAL_SIGNALS)
            fns[fn] = {
                "function": fn, "signals": {}, "weights": w, "contributions": {},
                "score": None, "tier": None, "policy_overrides": [],
                "dropped_signals": list(w.keys()),
                "explanation": f"{fn}: no evidence yet (all signals missing)",
                "label": "recommendation", "withheld_signals": hidden,
            }

    dup_item = session.exec(select(ReviewItem).where(ReviewItem.grievance_id == g.id, ReviewItem.kind == "dup")).first()
    partner_id = dup_item.related_id if dup_item and dup_item.related_id else None
    if partner_id is None and g.incident_id:
        sib = session.exec(select(Grievance).where(Grievance.incident_id == g.incident_id, Grievance.id != g.id)).first()
        partner_id = sib.id if sib else None
    if partner_id and session.get(Grievance, partner_id) is not None:
        fns["duplicate"] = public_fcaw(score("duplicate", cache.pair(g.id, partner_id), profiles, tiers))
    else:
        dup_w = profiles["duplicate"].weights
        fns["duplicate"] = {
            "function": "duplicate", "signals": {}, "weights": dup_w, "contributions": {},
            "score": None, "tier": None, "policy_overrides": [],
            "dropped_signals": list(dup_w.keys()),
            "explanation": "duplicate: no paired candidate or incident sibling yet",
            "label": "recommendation", "withheld_signals": 0,
        }

    cs = cache.for_case(g.id)
    signals_cache = {k: round(v, 4) for k, v in cs.values.items() if k not in INTERNAL_SIGNALS}
    missing = sorted(k for k in cs.missing if k not in INTERNAL_SIGNALS)
    return {
        "grievance_id": g.id, "profile": profile, "signals_cache": signals_cache,
        "missing_signals": missing, "withheld_signals": sum(1 for s in INTERNAL_SIGNALS if s in cs.values),
        "duplicate_partner": partner_id, "functions": fns, "label": "recommendation",
    }


@router.post("/demo/reset")
def reset_demo_clip(request: Request, clip: int | None = Query(default=None, ge=1, le=8),
                    user: str = Depends(require_user), session: Session = Depends(get_session)) -> dict:
    """Reset the active database to the deterministic district video demo state (DEMO_MODE only)."""
    st = request.app.state
    if not st.settings.demo_mode:
        raise HTTPException(403, "demo reset is a DEMO_MODE feature")
    scripts_dir = str(st.settings.repo_root / "scripts")
    import sys

    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    import seed_video_demo  # noqa: E402

    district = load_domain("district", st.settings.repo_root)
    st.domain = district
    set_place_allowlist(allowlist_from_domain(district))
    summary = seed_video_demo.seed_video_data(session, district, st.settings, clip=clip, reset_tables=True)
    from app.jobs.clock import OffsetClock
    from app.main import load_decision_core

    st.clock = OffsetClock()
    load_decision_core(st, st.settings, st.engine)
    return {"ok": True, "clip": clip, **summary}
