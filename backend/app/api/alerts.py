from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import Session, select

from app.api.deps import get_domain, get_session, require_user
from app.api.human import log_human
from app.db.models import Alert
from app.domain.models import DomainConfig

router = APIRouter(prefix="/api/alerts", tags=["alerts"])


def _out(a: Alert) -> dict:
    return {"id": a.id, "kind": a.kind, "grievance_id": a.grievance_id, "checkpoint": a.checkpoint, "tier": a.tier,
            "message": a.message, "acknowledged_by": a.acknowledged_by, "created_at": a.created_at}


@router.get("")
def list_alerts(kind: str | None = None, open: bool | None = None, limit: int = 200,
                session: Session = Depends(get_session)) -> list[dict]:
    q = select(Alert).order_by((Alert.kind != "emergency"), Alert.id.desc()).limit(max(1, min(limit, 1000)))
    if kind:
        q = q.where(Alert.kind == kind)
    if open is True:
        q = q.where(Alert.acknowledged_by.is_(None))
    elif open is False:
        q = q.where(Alert.acknowledged_by.is_not(None))
    return [_out(a) for a in session.exec(q)]


@router.get("/cadence")
def cadence_policy(domain: DomainConfig = Depends(get_domain)) -> dict:
    """Expose risk-tiered mock notification cadence from domain.yaml (RULE-9)."""
    tiers = []
    for tier in ("Critical", "High", "Medium", "Low"):
        cfg = domain.cadence.get(tier)
        if cfg is not None:
            tiers.append({"tier": tier, **cfg})
    return {"working_hours": domain.working_hours, "mock_only": True, "policy": "RULE-9", "tiers": tiers}


@router.post("/{alert_id}/ack")
def acknowledge(alert_id: int, user: str = Depends(require_user), session: Session = Depends(get_session)) -> dict:
    a = session.get(Alert, alert_id)
    if a is None:
        raise HTTPException(404, "alert not found")
    if a.acknowledged_by:
        raise HTTPException(409, f"already acknowledged by {a.acknowledged_by}")
    a.acknowledged_by = user
    session.add(a)
    log_human(session, user, f"alert:{a.kind}", a.grievance_id or f"alert:{a.id}", "ALERT_ACK",
              f"acknowledged at {datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC")
    session.commit()
    return _out(a)
