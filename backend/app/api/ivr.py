from fastapi import APIRouter

from app.api.deps import not_implemented

router = APIRouter(prefix="/api/ivr", tags=["ivr"])


@router.post("/missed-call")
def ivr_0():
    return not_implemented(4)
