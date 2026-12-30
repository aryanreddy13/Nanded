from fastapi import Depends, HTTPException, Request
from fastapi.responses import JSONResponse

from app.db.session import get_session  # noqa: F401  re-exported for routers
from app.auth import read_token
from app.citizen_auth import read_citizen_token
from app.domain.models import DomainConfig, Officer


def get_domain(request: Request) -> DomainConfig:
    """The rules in force now, checked against the database (app/rules/store.py)."""
    return request.app.state.rules.current()


def get_llm(request: Request):
    return request.app.state.llm


def get_voice(request: Request):
    return request.app.state.voice


def get_settings_dep(request: Request):
    return request.app.state.settings


def require_officer(request: Request) -> Officer:
    """The logged-in officer, from a signed bearer token and the active roster."""
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    st = request.app.state
    claims = read_token(token, st.settings.hmac_secret) if scheme.lower() == "bearer" else None
    officer = st.rules.current().officers.get(claims["sub"]) if claims and claims["dom"] == st.domain.name else None
    if officer is None:
        raise HTTPException(401, "officer login required", headers={"WWW-Authenticate": "Bearer"})
    return officer


def maybe_officer(request: Request) -> Officer | None:
    """The logged-in officer, or None for a citizen, on pages that both may open."""
    try:
        return require_officer(request)
    except HTTPException:
        return None


def maybe_citizen(request: Request) -> str | None:
    """The HMAC identity of the citizen who proved their phone number, or None."""
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    return read_citizen_token(token, request.app.state.settings.hmac_secret) if scheme.lower() == "bearer" else None


def require_user(officer: Officer = Depends(require_officer)) -> str:
    """The acting officer's ID, for RULE-5 HUMAN ledger entries."""
    return officer.officer_id


def require_supervisor(officer: Officer = Depends(require_officer)) -> str:
    if not is_supervisor(officer):
        raise HTTPException(403, "supervisor login required")
    return officer.officer_id


def is_supervisor(officer: Officer) -> bool:
    return officer.level >= 2


def require_taluka_head(officer: Officer = Depends(require_officer)) -> Officer:
    """Only officers the configuration names as Taluka Head (taluka_heads); being a supervisor is not enough."""
    if not officer.head_of_talukas:
        raise HTTPException(403, "only for the Taluka Head")
    return officer


def approver(officer: Officer) -> str | None:
    """RULE-8 sign-off comes from the login, never from the request body."""
    return officer.officer_id if is_supervisor(officer) else None


def not_implemented(phase: int) -> JSONResponse:
    return JSONResponse(status_code=501, content={"detail": "not implemented", "phase": phase})


def build_deps(request: Request, session):
    from app.notify.channels import Notifier
    from app.agents.deps import Deps

    st = request.app.state
    return Deps(session=session, domain=st.domain, llm=st.llm, case_memory=st.case_memory, calibrator=st.calibrator,
                profiles=st.profiles, tiers=st.tiers, notifier=Notifier.mock(session),
                notify_dispatcher=getattr(st, "notify_dispatcher", None),
                delay_model=getattr(st, "delay_model", None))
