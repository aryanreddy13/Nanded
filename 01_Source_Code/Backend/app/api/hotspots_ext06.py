"""Extension 06 API: recurring hotspots, Blast Radius, dependency graph, assets & preventive inspections."""
import json

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlmodel import Session, select

from app.api.deps import get_domain, get_session, is_supervisor, require_officer, require_supervisor
from app.core import hotspots_ext06 as hs
from app.db.models import AssetConnection, InfrastructureAsset, InspectionRecommendation
from app.domain.models import DomainConfig, Officer
from app.ledger import chain
from app.privacy.redact import redact

router = APIRouter(prefix="/api/ext06", tags=["hotspots-ext06"])


class AssetIn(BaseModel):
    id: str = Field(min_length=1, max_length=80)
    kind: str = Field(min_length=1, max_length=40)
    name: str = Field(min_length=1, max_length=160)
    taluka: str = Field(min_length=1, max_length=80)
    locality: str | None = None
    lat: float | None = None
    lon: float | None = None


class ConnectIn(BaseModel):
    from_asset_id: str = Field(min_length=1)
    to_asset_id: str = Field(min_length=1)
    relation: str = "CONNECTED_TO"
    source: str = "configured"
    verified: bool = False


class InspectionDecisionIn(BaseModel):
    decision: str = Field(pattern="^(approve|reject|request_more_info)$")
    note: str = Field(default="", max_length=1000)
    modified_scope: str | None = Field(default=None, max_length=500)


def _scoped(h: dict, department_id: str | None) -> dict:
    """An officer reads which cases of the own department are near, and only how many others there are."""
    if department_id is None:
        return h
    near = h["blast_radius"]["affected_cases"]
    own = [c for c in near if c["department_id"] == department_id]
    return {**h, "blast_radius": {**h["blast_radius"], "affected_cases": own, "other_departments": len(near) - len(own)}}


@router.get("/hotspots")
def list_hotspots(
    request: Request,
    classification: str | None = Query(default=None),
    officer: Officer = Depends(require_officer),
    session: Session = Depends(get_session),
    domain: DomainConfig = Depends(get_domain),
) -> list[dict]:
    """Department-scoped recurring hotspots (supervisors see all departments)."""
    dept = None if is_supervisor(officer) else officer.department_id
    items = hs.analyze_hotspots(session, domain, department_id=dept)
    items = [_scoped(h, dept) for h in items]
    if classification:
        items = [h for h in items if h["classification"] == classification]
    return items


@router.get("/hotspots/{hotspot_id}")
def get_hotspot(
    hotspot_id: str,
    officer: Officer = Depends(require_officer),
    session: Session = Depends(get_session),
    domain: DomainConfig = Depends(get_domain),
) -> dict:
    dept = None if is_supervisor(officer) else officer.department_id
    items = hs.analyze_hotspots(session, domain, department_id=dept)
    found = next((h for h in items if h["hotspot_id"] == hotspot_id), None)
    if found is None:
        raise HTTPException(404, "hotspot not found or outside department scope")
    found = _scoped(found, dept)
    graph = hs.build_dependency_graph(session, domain, found)
    return {**found, "graph": graph}


@router.get("/inspections")
def list_inspections(
    officer: Officer = Depends(require_officer),
    session: Session = Depends(get_session),
    domain: DomainConfig = Depends(get_domain),
) -> list[dict]:
    # Ensure pending recommendations exist for recurring hotspots visible to this officer
    dept = None if is_supervisor(officer) else officer.department_id
    for h in hs.analyze_hotspots(session, domain, department_id=dept):
        if h["classification"] == "recurring":
            g = hs.build_dependency_graph(session, domain, h)
            if g["hypotheses"]:
                hs.ensure_inspection_recommendation(session, domain, h, g["hypotheses"][0])
    session.commit()

    q = select(InspectionRecommendation).where(InspectionRecommendation.domain == domain.name).order_by(InspectionRecommendation.id.desc())
    if not is_supervisor(officer):
        q = q.where(InspectionRecommendation.department_id == officer.department_id)
    rows = session.exec(q).all()
    return [
        {
            "id": r.id,
            "hotspot_id": r.hotspot_id,
            "root_cause": r.root_cause,
            "department_id": r.department_id,
            "supporting_grievance_ids": json.loads(r.supporting_grievance_ids_json or "[]"),
            "suggested_scope": r.suggested_scope,
            "reason": r.reason,
            "status": r.status,
            "task_id": r.task_id,
            "decided_by": r.decided_by,
            "decided_at": r.decided_at,
            "decision_note": r.decision_note,
            "policy_version": r.policy_version,
        }
        for r in rows
    ]


@router.post("/inspections/{rec_id}/decide")
def decide_inspection(
    rec_id: int,
    body: InspectionDecisionIn,
    supervisor: str = Depends(require_supervisor),
    session: Session = Depends(get_session),
    domain: DomainConfig = Depends(get_domain),
) -> dict:
    note, scope = redact(body.note).text, redact(body.modified_scope).text if body.modified_scope else None
    try:
        updated = chain.in_one(session, lambda record: hs.decide_inspection(session, domain, rec_id, body.decision, supervisor, note, scope, record=record))
    except KeyError as e:
        raise HTTPException(404, str(e)) from e
    except ValueError as e:
        raise HTTPException(409, str(e)) from e
    return {
        "id": updated.id,
        "status": updated.status,
        "task_id": updated.task_id,
        "decided_by": updated.decided_by,
        "decision_note": updated.decision_note,
    }


@router.post("/assets", status_code=201)
def create_asset(
    body: AssetIn,
    supervisor: str = Depends(require_supervisor),
    session: Session = Depends(get_session),
    domain: DomainConfig = Depends(get_domain),
) -> dict:
    if session.get(InfrastructureAsset, body.id) is not None:
        raise HTTPException(409, "an asset with this id already exists")
    asset = InfrastructureAsset(
        id=body.id, domain=domain.name, kind=body.kind, name=body.name,
        taluka=body.taluka, locality=body.locality, lat=body.lat, lon=body.lon,
    )
    session.add(asset)
    session.commit()
    return {"id": asset.id, "domain": asset.domain, "name": asset.name}


@router.post("/assets/connect", status_code=201)
def connect_assets(
    body: ConnectIn,
    supervisor: str = Depends(require_supervisor),
    session: Session = Depends(get_session),
) -> dict:
    for a in (body.from_asset_id, body.to_asset_id):
        if session.get(InfrastructureAsset, a) is None:
            raise HTTPException(404, f"unknown asset {a}")
    if body.from_asset_id == body.to_asset_id or session.get(AssetConnection, (body.from_asset_id, body.to_asset_id)) is not None:
        raise HTTPException(409, "these assets are already connected")
    conn = AssetConnection(
        from_asset_id=body.from_asset_id, to_asset_id=body.to_asset_id,
        relation=body.relation, source=body.source, verified=body.verified,
    )
    session.add(conn)
    session.commit()
    return {"from": conn.from_asset_id, "to": conn.to_asset_id, "relation": conn.relation, "verified": conn.verified}
