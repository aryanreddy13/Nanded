from fastapi import APIRouter

from app.api.deps import not_implemented

router = APIRouter(prefix="/api", tags=["review"])


@router.get("/review-queue")
def review_0():
    return not_implemented(1)


@router.post("/review/{item_id}/decision")
def review_1(item_id: str):
    return not_implemented(1)
