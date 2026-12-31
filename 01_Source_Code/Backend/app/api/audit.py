import json
from datetime import datetime, timezone

from fastapi import APIRouter, Depends
from sqlmodel import Session, select

from app.api.deps import get_session, is_supervisor, require_officer
from app.core.own_work import own_cases
from app.db.models import Grievance, LedgerEntry
from app.domain.models import Officer
from app.ledger.chain import GENESIS, verify

router = APIRouter(prefix="/api/audit-logs", tags=["audit"])


@router.get("")
def audit_logs(limit: int = 100, me: Officer = Depends(require_officer), session: Session = Depends(get_session)) -> list[dict]:
    """The newest entries; a department gets those of its own cases and its own actions."""
    limit = max(1, min(limit, 500))
    q = select(LedgerEntry).order_by(LedgerEntry.seq.desc())
    if is_supervisor(me):
        rows = session.exec(q.limit(limit)).all()
    else:
        own = set(session.exec(select(Grievance.id).where(own_cases(me.officer_id))))
        rows = [e for e in session.exec(q.limit(5000)) if (r := json.loads(e.record_json)).get("record_id") in own or r.get("user_id") == me.officer_id][:limit]
    return [
        {"seq": e.seq, "hash": e.hash, "prev_hash": e.prev_hash, "created_at": e.created_at, "record": json.loads(e.record_json)}
        for e in reversed(rows)
    ]


@router.get("/head")
def audit_head(session: Session = Depends(get_session)) -> dict:
    """Today's chain head: publish this hash (e.g. on the dashboard) so later tampering is detectable."""
    last = session.exec(select(LedgerEntry).order_by(LedgerEntry.seq.desc()).limit(1)).first()
    return {"date": datetime.now(timezone.utc).date().isoformat(), "hash": last.hash if last else GENESIS,
            "seq": last.seq if last else 0}


@router.get("/verify")
def audit_verify(session: Session = Depends(get_session)) -> dict:
    r = verify(session)
    return {"ok": r.ok, "checked": r.checked, "first_broken_seq": r.first_broken_seq}
