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


@router.get("/root-causes")
def list_root_causes(request: Request, session: Session = Depends(get_session),
                     domain: DomainConfig = Depends(get_domain)) -> list[dict]:
    from app.core.graph.grievance_graph import build_graph, root_causes

    G = build_graph(session, domain)
    return root_causes(G, request.app.state.profiles, request.app.state.tiers)


@router.get("/graph")
def get_graph(request: Request, session: Session = Depends(get_session),
              domain: DomainConfig = Depends(get_domain)) -> dict:
    from app.core.graph.grievance_graph import build_graph, serialize_graph

    G = build_graph(session, domain)
    return serialize_graph(G, domain, request.app.state.profiles, request.app.state.tiers)


@router.get("/root-causes/{rc_id:path}/brief")
def root_cause_brief(rc_id: str, request: Request, session: Session = Depends(get_session),
                     domain: DomainConfig = Depends(get_domain)) -> dict:
    from fastapi import HTTPException
    from app.core.graph.brief import permanent_fix_brief
    from app.core.graph.grievance_graph import build_graph, root_causes

    G = build_graph(session, domain)
    rcs = root_causes(G, request.app.state.profiles, request.app.state.tiers)
    rc = next((r for r in rcs if r["id"] == rc_id or r["asset_or_location"] == rc_id), None)
    if rc is None:
        raise HTTPException(404, "root cause not found")
    return {"id": rc["id"], "brief": permanent_fix_brief(rc, request.app.state.llm), "label": "recommendation"}


@router.get("/silent-zones")
def list_silent_zones(request: Request, session: Session = Depends(get_session),
                      domain: DomainConfig = Depends(get_domain)) -> list[dict]:
    from app.insights.silent_zones import silent_zones

    clock = getattr(request.app.state, "clock", None)
    as_of = clock.now().date() if clock else None
    return silent_zones(session, domain, as_of=as_of)


@router.get("/timeline")
def list_timeline(
    request: Request,
    step: str = Query("week", pattern="^(week|day)$"),
    session: Session = Depends(get_session),
    domain: DomainConfig = Depends(get_domain),
) -> list[dict]:
    from app.insights.timeline import timeline

    clock = getattr(request.app.state, "clock", None)
    date_to = clock.now().date() if clock else None
    return timeline(session, domain, date_to=date_to, step=step)
