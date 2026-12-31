from datetime import datetime, timezone

from dataclasses import asdict
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlmodel import Session

from app.api.deps import get_session, require_supervisor
from app.db.seed import needs_reseed, seed_domain
from app.domain.loader import DomainConfigError, load_domain
from app.ledger.chain import append
from app.ledger.records import HumanRecord
from app.privacy.redact import allowlist_from_domain, set_place_allowlist

router = APIRouter(prefix="/api/admin", tags=["admin"])


@router.post("/config/switch")
def switch_domain(
    domain: str, request: Request, user: str = Depends(require_supervisor), session: Session = Depends(get_session)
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
    request.app.state.rules.start()  # the version in force in this domain
    set_place_allowlist(allowlist_from_domain(new_domain))
    append(session, HumanRecord(actor="HUMAN", user_id=user, timestamp=datetime.now(timezone.utc),
                                tool="config_switch", record_id=f"domain:{domain}", decision="SWITCH_DOMAIN"))
    return {"domain": new_domain.name, "categories": len(new_domain.categories)}


class TickIn(BaseModel):
    advance_hours: float | None = Field(default=None, ge=0, le=24 * 60)


@router.post("/watchdog/tick")
def watchdog_tick(request: Request, body: TickIn | None = None, user: str = Depends(require_supervisor),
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
