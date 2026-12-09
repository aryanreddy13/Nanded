from fastapi import APIRouter

from app.api.deps import not_implemented

router = APIRouter(prefix="/api/alerts", tags=["alerts"])


@router.get("")
def alerts_0():
    return not_implemented(2)
