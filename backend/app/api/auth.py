from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlmodel import Session

from app.api.deps import get_domain, get_session, get_settings_dep
from app.api.human import log_human
from app.auth import check_password, make_token
from app.domain.models import DomainConfig

router = APIRouter(prefix="/api/auth", tags=["auth"])


class LoginIn(BaseModel):
    officer_id: str = Field(min_length=1, max_length=50)
    password: str = Field(min_length=1, max_length=200)


@router.post("/login")
def login(body: LoginIn, request: Request, session: Session = Depends(get_session),
          domain: DomainConfig = Depends(get_domain), settings=Depends(get_settings_dep)) -> dict:
    officer_id = body.officer_id.strip()
    throttle = request.app.state.login_throttle
    key = (request.client.host if request.client else "", officer_id)
    if throttle.blocked(key):
        raise HTTPException(429, "too many failed logins; try again in a few minutes")
    officer = domain.officers.get(officer_id)
    if not check_password(session, domain.name, officer_id, body.password) or officer is None:
        throttle.failed(key)
        raise HTTPException(401, "wrong officer ID or password")
    throttle.succeeded(key)
    log_human(session, officer_id, "auth", f"officer:{officer_id}", "LOGIN")
    session.commit()
    return {"token": make_token(officer_id, domain.name, settings.hmac_secret), "officer_id": officer_id,
            "name": officer.name, "department_id": officer.department_id, "level": officer.level}
