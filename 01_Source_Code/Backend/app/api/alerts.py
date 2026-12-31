from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import Session, select

from app.api.deps import get_session, is_supervisor, require_officer
from app.api.human import log_human
from app.core.own_work import involved, own_cases
from app.db.models import Alert, Grievance
from app.domain.models import Officer

router = APIRouter(prefix="/api/alerts", tags=["alerts"])


def _out(a: Alert) -> dict:
    return {"id": a.id, "kind": a.kind, "grievance_id": a.grievance_id, "checkpoint": a.checkpoint, "tier": a.tier,
            "message": a.message, "acknowledged_by": a.acknowledged_by, "created_at": a.created_at}


@router.get("")
def list_alerts(kind: str | None = None, open: bool | None = None, limit: int = 200, me: Officer = Depends(require_officer),
                session: Session = Depends(get_session)) -> list[dict]:
    q = select(Alert).order_by((Alert.kind != "emergency"), Alert.id.desc()).limit(max(1, min(limit, 1000)))
    if not is_supervisor(me):  # a department sees what concerns its own cases
        q = q.where(Alert.grievance_id.in_(select(Grievance.id).where(own_cases(me.officer_id))))
    if kind:
        q = q.where(Alert.kind == kind)
    if open is True:
        q = q.where(Alert.acknowledged_by.is_(None))
    elif open is False:
        q = q.where(Alert.acknowledged_by.is_not(None))
    return [_out(a) for a in session.exec(q)]


@router.post("/{alert_id}/ack")
def acknowledge(alert_id: int, me: Officer = Depends(require_officer), session: Session = Depends(get_session)) -> dict:
    a = session.get(Alert, alert_id)
    if a is None:
        raise HTTPException(404, "alert not found")
    g, user = session.get(Grievance, a.grievance_id or ""), me.officer_id
    if not is_supervisor(me) and (g is None or not involved(session, g, me)):
        raise HTTPException(403, "another department has this case")
    if a.acknowledged_by:
        raise HTTPException(409, f"already acknowledged by {a.acknowledged_by}")
    a.acknowledged_by = user
    session.add(a)
    log_human(session, user, f"alert:{a.kind}", a.grievance_id or f"alert:{a.id}", "ALERT_ACK",
              f"acknowledged at {datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC")
    session.commit()
    return _out(a)
