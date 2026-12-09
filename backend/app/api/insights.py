from fastapi import APIRouter, Depends, Query, Request
from sqlmodel import Session

from app.api.deps import get_domain, get_session
from app.domain.models import DomainConfig
from app.insights.bottlenecks import bottlenecks
from app.insights.hotspots import hotspots

router = APIRouter(prefix="/api/insights", tags=["insights"])


@router.get("/bottlenecks")
def list_bottlenecks(request: Request, window_days: int = Query(30, ge=1, le=3650),
                     session: Session = Depends(get_session)) -> list[dict]:
    clock = getattr(request.app.state, "clock", None)
    return bottlenecks(session, window_days, clock.now() if clock else None)


@router.get("/hotspots")
def list_hotspots(res: int = Query(7, ge=5, le=10), session: Session = Depends(get_session),
                  domain: DomainConfig = Depends(get_domain)) -> dict:
    return hotspots(session, domain, res=res)
