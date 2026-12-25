import json
from datetime import datetime, timezone

from fastapi import APIRouter, Depends
from sqlmodel import Session, select

from app.api.deps import get_session, require_officer
from app.db.models import LedgerEntry
from app.ledger.chain import GENESIS, verify

router = APIRouter(prefix="/api/audit-logs", tags=["audit"])


@router.get("", dependencies=[Depends(require_officer)])
def audit_logs(limit: int = 100, session: Session = Depends(get_session)) -> list[dict]:
    limit = max(1, min(limit, 500))
    rows = session.exec(select(LedgerEntry).order_by(LedgerEntry.seq.desc()).limit(limit)).all()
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
