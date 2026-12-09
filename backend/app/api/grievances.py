from fastapi import APIRouter

from app.api.deps import not_implemented

router = APIRouter(prefix="/api/grievances", tags=["grievances"])


@router.post("")
def grievances_0():
    return not_implemented(1)


@router.get("/{gid}")
def grievances_1(gid: str):
    return not_implemented(1)


@router.patch("/{gid}/assign")
def grievances_2(gid: str):
    return not_implemented(1)


@router.patch("/{gid}/status")
def grievances_3(gid: str):
    return not_implemented(1)


@router.post("/{gid}/closure-report")
def grievances_4(gid: str):
    return not_implemented(3)


@router.post("/{gid}/dispute")
def grievances_5(gid: str):
    return not_implemented(3)


@router.post("/{gid}/confirm")
def grievances_6(gid: str):
    return not_implemented(3)
