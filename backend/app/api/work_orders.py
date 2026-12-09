from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlmodel import Session

from app.api.deps import get_domain, get_session, require_user
from app.api.human import log_human, set_status
from app.core.lifecycle import assignment_problem, officer_of
from app.db.models import Grievance, GrievanceStatus, WorkOrder
from app.domain.models import DomainConfig
from app.notify.channels import Notifier, OutgoingMessage

router = APIRouter(prefix="/api/work-orders", tags=["work_orders"])


class WorkOrderIn(BaseModel):
    grievance_id: str = Field(min_length=1)
    officer_id: str = Field(min_length=1)
    instructions: str = Field(min_length=1, max_length=2000)


@router.post("", status_code=201)
def create_work_order(body: WorkOrderIn, user: str = Depends(require_user), session: Session = Depends(get_session),
                      domain: DomainConfig = Depends(get_domain)) -> dict:
    g = session.get(Grievance, body.grievance_id)
    if g is None:
        raise HTTPException(404, "grievance not found")
    cat = domain.categories.get(g.category_id) if g.category_id else None
    if cat is None:
        raise HTTPException(409, "set a category before issuing a work order")
    problem = assignment_problem(officer_of(domain, body.officer_id), cat, g.taluka)
    if problem:
        raise HTTPException(400, problem)
    wo = WorkOrder(grievance_id=g.id, officer_id=body.officer_id, instructions=body.instructions, created_by=user)
    session.add(wo)
    if g.status == GrievanceStatus.ASSIGNED:
        set_status(session, g, GrievanceStatus.IN_PROGRESS, user, "work order issued")
    log_human(session, user, "work_order", g.id, "WORK_ORDER", f"to {body.officer_id}")
    Notifier.mock(session).send(OutgoingMessage(channel="email", recipient_ref=f"officer:{body.officer_id}",
                                                template="work_order", body=f"Work order for {g.id}: {body.instructions}",
                                                grievance_id=g.id, tier=g.priority.title()))
    session.commit()
    return {"work_order_id": wo.id, "grievance_id": g.id, "status": g.status}
