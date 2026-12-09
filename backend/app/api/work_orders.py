from fastapi import APIRouter

from app.api.deps import not_implemented

router = APIRouter(prefix="/api/work-orders", tags=["work_orders"])


@router.post("")
def work_orders_0():
    return not_implemented(1)
