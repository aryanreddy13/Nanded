from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlmodel import Session

from app.api.deps import get_session, require_user
from app.db.seed import needs_reseed, seed_domain
from app.domain.loader import DomainConfigError, load_domain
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
    if needs_reseed(session, new_domain):
        seed_domain(session, new_domain)
    request.app.state.domain = new_domain
    from app.main import load_decision_core

    load_decision_core(request.app.state, settings, request.app.state.engine)
    set_place_allowlist(allowlist_from_domain(new_domain))
    append(session, HumanRecord(actor="HUMAN", user_id=user, timestamp=datetime.now(timezone.utc),
                                tool="config_switch", record_id=f"domain:{domain}", decision="SWITCH_DOMAIN"))
    return {"domain": new_domain.name, "categories": len(new_domain.categories)}
