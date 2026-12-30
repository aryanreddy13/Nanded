"""Extension 05 API: temporary Redis state (24h TTL) for unfinished drafts & officer WIP."""
import json
from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel, Field
from sqlmodel import Session

from app.api.deps import get_domain, get_session, maybe_citizen, maybe_officer, require_officer
from app.db.models import Draft, SubmissionIdempotency
from app.domain.models import DomainConfig, Officer
from app.rules import questions
from app.temp_state import TempStateForbidden, TempStateUnavailable

router = APIRouter(prefix="/api/temp", tags=["temp-state"])


def _store(request: Request):
    st = getattr(request.app.state, "temp_state", None)
    if st is None:
        raise HTTPException(503, "temporary state store is not configured")
    return st


def _owner(request: Request, session_token: str | None) -> str:
    """Derive ownership from authenticated session or scoped anonymous session header."""
    officer = maybe_officer(request)
    if officer is not None:
        return f"officer:{officer.officer_id}"
    cit = maybe_citizen(request)
    if cit is not None:
        return f"citizen:{cit[:24]}"
    if session_token and len(session_token.strip()) >= 8:
        return f"anon:{session_token.strip()[:64]}"
    raise HTTPException(401, "session token or login required for temporary state")


MAX_CHARS = 64_000


def _small(payload: dict[str, Any]) -> None:
    if len(json.dumps(payload, default=str)) > MAX_CHARS:
        raise HTTPException(413, "too much for the temporary store")


class TempDraftIn(BaseModel):
    payload: dict[str, Any] = Field(default_factory=dict)
    idempotency_key: str | None = Field(default=None, max_length=128)


class OfficerWipIn(BaseModel):
    payload: dict[str, Any] = Field(default_factory=dict)


@router.put("/drafts/{draft_id}")
def save_temp_draft(
    draft_id: str,
    body: TempDraftIn,
    request: Request,
    x_session_id: str | None = Header(default=None),
    domain: DomainConfig = Depends(get_domain),
) -> dict:
    """Autosave an unfinished draft with a strict 24-hour TTL. Returns 503 if Redis is unavailable."""
    owner = _owner(request, x_session_id)
    store = _store(request)
    _small(body.payload)
    data = {
        "data": body.payload,
        "idempotency_key": body.idempotency_key,
        "policy_version": domain.policy_version,
    }
    try:
        meta = store.put("draft", draft_id, owner, data)
    except TempStateForbidden as e:
        raise HTTPException(403, str(e)) from e
    except TempStateUnavailable as e:
        raise HTTPException(503, "could not save draft right now; temporary store unavailable") from e
    return {
        "status": "saved",
        "draft_id": draft_id,
        "expires_in_s": meta["expires_in_s"],
        "policy_version": domain.policy_version,
        "store": store.kind,
    }


@router.get("/drafts/{draft_id}")
def get_temp_draft(
    draft_id: str,
    request: Request,
    x_session_id: str | None = Header(default=None),
    domain: DomainConfig = Depends(get_domain),
    session: Session = Depends(get_session),
) -> dict:
    """Resume an unfinished draft within 24 hours; revalidates against active Extension 01 policy schema."""
    owner = _owner(request, x_session_id)
    store = _store(request)
    try:
        rec = store.get("draft", draft_id, owner, refresh_ttl=True)
    except TempStateForbidden as e:
        raise HTTPException(403, str(e)) from e
    except TempStateUnavailable as e:
        raise HTTPException(503, "temporary store unavailable") from e

    if rec is None:
        # Check whether it was already submitted in the primary DB
        row = session.get(Draft, draft_id)
        if row and row.confirmed and row.grievance_id:
            return {"status": "submitted", "draft_id": draft_id, "grievance_id": row.grievance_id}
        raise HTTPException(404, "draft expired or not found")

    wrapped = rec["payload"]
    inner = wrapped.get("data") or {}
    idem = wrapped.get("idempotency_key")
    if idem:
        hit = session.get(SubmissionIdempotency, idem)
        if hit is not None:
            # Server may have crashed after DB commit before Redis cleanup: clean up safely now
            try:
                store.delete("draft", draft_id, owner)
            except TempStateUnavailable:
                pass
            return {"status": "submitted", "draft_id": draft_id, "grievance_id": hit.grievance_id}

    # Revalidate against active Extension 01 schema without losing saved answers
    cat_id = inner.get("category_id")
    taluka = inner.get("taluka")
    saved_answers = inner.get("answers") or {}
    cat = domain.rule(cat_id, taluka) if cat_id else None
    newly_required = questions.open_questions(domain, cat, saved_answers) if cat else []
    return {
        "status": "draft",
        "draft_id": draft_id,
        "payload": inner,
        "idempotency_key": idem,
        "saved_policy_version": wrapped.get("policy_version"),
        "active_policy_version": domain.policy_version,
        "newly_required_fields": newly_required,
        "expires_in_s": rec["expires_in_s"],
    }


@router.delete("/drafts/{draft_id}")
def delete_temp_draft(
    draft_id: str,
    request: Request,
    x_session_id: str | None = Header(default=None),
) -> dict:
    owner = _owner(request, x_session_id)
    store = _store(request)
    try:
        removed = store.delete("draft", draft_id, owner)
    except TempStateForbidden as e:
        raise HTTPException(403, str(e)) from e
    except TempStateUnavailable as e:
        raise HTTPException(503, "temporary store unavailable") from e
    return {"deleted": removed}


@router.put("/officer-wip/{grievance_id}")
def save_officer_wip(
    grievance_id: str,
    body: OfficerWipIn,
    request: Request,
    officer: Officer = Depends(require_officer),
) -> dict:
    """Temporary officer work-in-progress (24h TTL). Completed actions always persist in the primary DB."""
    owner = f"officer:{officer.officer_id}"
    store = _store(request)
    _small(body.payload)
    try:
        meta = store.put("officer_wip", f"{officer.officer_id}:{grievance_id}", owner, body.payload)
    except TempStateUnavailable as e:
        raise HTTPException(503, "temporary store unavailable") from e
    return {"status": "saved", "grievance_id": grievance_id, "expires_in_s": meta["expires_in_s"]}


@router.get("/officer-wip/{grievance_id}")
def get_officer_wip(
    grievance_id: str,
    request: Request,
    officer: Officer = Depends(require_officer),
) -> dict:
    owner = f"officer:{officer.officer_id}"
    store = _store(request)
    try:
        rec = store.get("officer_wip", f"{officer.officer_id}:{grievance_id}", owner, refresh_ttl=True)
    except TempStateUnavailable as e:
        raise HTTPException(503, "temporary store unavailable") from e
    if rec is None:
        raise HTTPException(404, "no temporary work-in-progress found")
    return {"status": "saved", "grievance_id": grievance_id, "payload": rec["payload"], "expires_in_s": rec["expires_in_s"]}
