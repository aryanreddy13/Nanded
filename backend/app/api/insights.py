from fastapi import APIRouter

from app.api.deps import not_implemented

router = APIRouter(prefix="/api/insights", tags=["insights"])


@router.get("/bottlenecks")
def insights_0():
    return not_implemented(2)
