from fastapi import Header, HTTPException, Request
from fastapi.responses import JSONResponse

from app.db.session import get_session  # noqa: F401  re-exported for routers
from app.domain.models import DomainConfig


def get_domain(request: Request) -> DomainConfig:
    return request.app.state.domain


def get_llm(request: Request):
    return request.app.state.llm


def get_voice(request: Request):
    return request.app.state.voice


def get_settings_dep(request: Request):
    return request.app.state.settings


def require_user(x_user_id: str | None = Header(default=None)) -> str:
    """Demo auth: human endpoints must name the acting user (RULE-5 HUMAN entries need a user_id)."""
    if not x_user_id or not x_user_id.strip():
        raise HTTPException(status_code=400, detail="X-User-Id header required")
    return x_user_id.strip()


def not_implemented(phase: int) -> JSONResponse:
    return JSONResponse(status_code=501, content={"detail": "not implemented", "phase": phase})


def build_deps(request: Request, session):
    from app.notify.channels import Notifier
    from app.agents.deps import Deps

    st = request.app.state
    return Deps(session=session, domain=st.domain, llm=st.llm, case_memory=st.case_memory, calibrator=st.calibrator,
                profiles=st.profiles, tiers=st.tiers, notifier=Notifier.mock(session),
                delay_model=getattr(st, "delay_model", None))
