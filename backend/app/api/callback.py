"""Call Me Now, for a citizen who proved their phone number with a code (app/callback.py)."""
import hmac

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, StrictBool, field_validator

from app.api.auth import DEMO_CITIZEN, Mobile
from app.api.deps import get_settings_dep, maybe_citizen
from app.callback import CallbackRefused
from app.privacy.identity import hmac_identity

router = APIRouter(prefix="/voice/callback", tags=["callback"])
_STATUS = {"off": 503, "store": 503, "active": 409, "cooldown": 429, "limit": 429}


class CallbackIn(BaseModel):
    phone: Mobile
    consent: StrictBool

    @field_validator("consent")
    @classmethod
    def _given(cls, v: bool) -> bool:
        if not v:
            raise ValueError("the citizen must agree to be called")
        return v


def _citizen(request: Request) -> str:
    who = maybe_citizen(request)
    if who is None:
        raise HTTPException(401, {"reason": "login"})
    return who


@router.get("/info")
def info(request: Request) -> dict:
    """What is set up; holds nothing private."""
    return request.app.state.callback.info()


@router.post("/request")
def request_call(body: CallbackIn, request: Request, settings=Depends(get_settings_dep)) -> dict:
    who = _citizen(request)
    if hmac.compare_digest(who, hmac_identity(DEMO_CITIZEN, settings.hmac_secret)):
        raise HTTPException(403, {"reason": "demo"})  # a made-up citizen: no number was proved
    if not hmac.compare_digest(who, hmac_identity(body.phone, settings.hmac_secret)):
        raise HTTPException(403, {"reason": "not_yours"})  # nobody has somebody else's phone rung
    try:
        return request.app.state.callback.request(who, body.phone)
    except CallbackRefused as e:
        detail: dict = {"reason": e.reason}
        if e.reason in ("refused", "unreachable", "uncertain"):
            detail["sarvam_status"] = e.sarvam_status
        if e.retry_after_s is not None:
            detail["retry_after_s"] = e.retry_after_s
        raise HTTPException(_STATUS.get(e.reason, 502), detail, {"Retry-After": str(e.retry_after_s)} if e.retry_after_s else None) from e


@router.get("/mine")
def my_call(request: Request) -> dict:
    """The latest call of this citizen, with what Sarvam says came of it."""
    return request.app.state.callback.latest(_citizen(request))
