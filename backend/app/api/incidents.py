from fastapi import APIRouter

from app.api.deps import not_implemented

router = APIRouter(prefix="/api/incidents", tags=["incidents"])


@router.get("")
def incidents_0():
    return not_implemented(2)
