from fastapi import APIRouter

from app.api.deps import not_implemented

router = APIRouter(prefix="/api/intake", tags=["intake"])


@router.post("/draft")
def intake_0():
    return not_implemented(1)
