import json

from fastapi import APIRouter, Depends
from sqlmodel import Session, select

from app.api.deps import get_session
from app.db.models import LedgerEntry
from app.ledger.chain import verify

router = APIRouter(prefix="/api/audit-logs", tags=["audit"])


@router.get("")
def audit_logs(limit: int = 100, session: Session = Depends(get_session)) -> list[dict]:
    limit = max(1, min(limit, 500))
    rows = session.exec(select(LedgerEntry).order_by(LedgerEntry.seq.desc()).limit(limit)).all()
    return [
        {"seq": e.seq, "hash": e.hash, "prev_hash": e.prev_hash, "created_at": e.created_at, "record": json.loads(e.record_json)}
        for e in reversed(rows)
    ]


@router.get("/verify")
def audit_verify(session: Session = Depends(get_session)) -> dict:
    r = verify(session)
    return {"ok": r.ok, "checked": r.checked, "first_broken_seq": r.first_broken_seq}
