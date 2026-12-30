import re
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import AfterValidator, BaseModel, Field
from sqlmodel import Session

from app.api.deps import get_domain, get_session, get_settings_dep
from app.api.human import log_human
from app.auth import check_password, make_token
from app.citizen_auth import CodeProblem, make_citizen_token
from app.domain.models import DomainConfig
from app.privacy.identity import hmac_identity, normalise_phone

router = APIRouter(prefix="/api/auth", tags=["auth"])


class LoginIn(BaseModel):
    officer_id: str = Field(min_length=1, max_length=50)
    password: str = Field(min_length=1, max_length=200)


@router.post("/login")
def login(body: LoginIn, request: Request, session: Session = Depends(get_session),
          domain: DomainConfig = Depends(get_domain), settings=Depends(get_settings_dep)) -> dict:
    officer_id = body.officer_id.strip().upper()  # every ID is in capitals; how it was typed does not matter
    throttle = request.app.state.login_throttle
    key = (request.client.host if request.client else "", officer_id)
    if throttle.blocked(key):
        raise HTTPException(429, "too many failed logins; try again in a few minutes")
    officer = domain.officers.get(officer_id)
    if not check_password(session, domain.name, officer_id, body.password) or officer is None:
        throttle.failed(key)
        raise HTTPException(401, "wrong department or password")
    throttle.succeeded(key)
    log_human(session, officer_id, "auth", f"officer:{officer_id}", "LOGIN")
    session.commit()
    return {"token": make_token(officer_id, domain.name, settings.hmac_secret), "officer_id": officer_id, "login_id": domain.accounts.login_id(officer_id, domain.departments),
            "name": officer.name, "department_id": officer.department_id, "level": officer.level}


@router.get("/citizen/config")
def citizen_config(request: Request, settings=Depends(get_settings_dep)) -> dict:
    return {"enabled": request.app.state.verifier is not None, "demo": settings.demo_mode}


DEMO_CITIZEN = "0000000000"  # not a possible mobile number, so a demo login never matches a real person's case


@router.post("/citizen/demo")
def demo_login(settings=Depends(get_settings_dep)) -> dict:
    """DEMO_MODE only: log in as a made-up citizen without a code. It proves nothing about anybody."""
    if not settings.demo_mode:
        raise HTTPException(404, "not found")
    token, exp = make_citizen_token(DEMO_CITIZEN, settings.hmac_secret)
    return {"token": token, "expires_at": exp}


def _mobile(v: str) -> str:
    phone = normalise_phone(v)
    if not re.fullmatch(r"[6-9]\d{9}", phone):
        raise ValueError("phone must be a 10-digit Indian mobile number")
    return phone


Mobile = Annotated[str, Field(max_length=20), AfterValidator(_mobile)]


class CodeIn(BaseModel):
    phone: Mobile


class CitizenLoginIn(CodeIn):
    code: str = Field(pattern=r"^\d{4,10}$")


_REFUSED = {"unverified": 403, "limit": 429, "expired": 410, "setup": 503, "down": 503}


def _verifier(request: Request):
    if request.app.state.verifier is None:
        raise HTTPException(503, "citizen login is not set up")
    return request.app.state.verifier


def _refuse(e: CodeProblem) -> HTTPException:
    return HTTPException(_REFUSED[e.kind], {"message": f"login code: {e.kind}", "twilio_code": e.code})


def text_code(request: Request, phone: str) -> None:
    """Text a one-time code to this number, within the limits."""
    verifier, secret = _verifier(request), request.app.state.settings.hmac_secret
    if not request.app.state.code_limits.may_send(hmac_identity(phone, secret), request.client.host if request.client else ""):
        raise HTTPException(429, "too many codes; wait before asking for another")
    try:
        verifier.send(phone)
    except CodeProblem as e:
        raise _refuse(e) from e


def check_code(request: Request, phone: str, code: str) -> None:
    """Raises unless this is the code that was sent to this number."""
    verifier, secret = _verifier(request), request.app.state.settings.hmac_secret
    if not request.app.state.code_limits.may_try(hmac_identity(phone, secret)):
        raise HTTPException(429, "too many tries; wait before trying again")
    try:
        right = verifier.matches(phone, code)
    except CodeProblem as e:
        raise _refuse(e) from e
    if not right:
        raise HTTPException(401, "wrong code")


@router.post("/citizen/code", status_code=202)
def send_code(body: CodeIn, request: Request) -> dict:
    """Text a one-time code to the citizen's phone."""
    text_code(request, body.phone)
    return {"sent": True}


@router.post("/citizen")
def citizen_login(body: CitizenLoginIn, request: Request, settings=Depends(get_settings_dep)) -> dict:
    """Log in only when the code typed in is the one that was sent."""
    check_code(request, body.phone, body.code)
    token, exp = make_citizen_token(body.phone, settings.hmac_secret)
    return {"token": token, "expires_at": exp}
