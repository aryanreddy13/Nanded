from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlmodel import Session, select

from app.api.deps import get_domain, get_session, require_supervisor
from app.api.human import log_human
from app.db.models import DepartmentTask, Grievance, GrievanceStatus, TaskStatus, WorkOrder
from app.domain.models import DomainConfig
from app.notify.channels import Notifier, OutgoingMessage
from app.notify.graph import trigger_notify
from app.notify.updates import announce
from app.rules.activate import settle

router = APIRouter(prefix="/api/work-orders", tags=["work_orders"])


class WorkOrderIn(BaseModel):
    grievance_id: str = Field(min_length=1)
    officer_id: str | None = None  # the department; without one: the department that has the case
    instructions: str = Field(min_length=1, max_length=2000)


@router.post("", status_code=201)
def create_work_order(body: WorkOrderIn, request: Request, user: str = Depends(require_supervisor),
                      session: Session = Depends(get_session), domain: DomainConfig = Depends(get_domain)) -> dict:
    """An instruction from the supervisor to the department that has the case, or to one with a task in it. The case itself
    does not change."""
    g = session.get(Grievance, body.grievance_id)
    if g is None:
        raise HTTPException(404, "grievance not found")
    if g.status in (GrievanceStatus.PROVISIONALLY_CLOSED, GrievanceStatus.CLOSED):
        raise HTTPException(409, f"this case is {g.status}")
    to = body.officer_id or g.officer_id
    parts = session.exec(select(DepartmentTask.officer_id).where(DepartmentTask.grievance_id == g.id, DepartmentTask.status != TaskStatus.COMPLETED)).all()
    if to is None or to not in (g.officer_id, *parts):
        raise HTTPException(400, "only the department that has this case, or one with a task in it, can get an instruction")
    wo = WorkOrder(grievance_id=g.id, officer_id=to, instructions=body.instructions, created_by=user)
    session.add(wo)
    log_human(session, user, "work_order", g.id, "WORK_ORDER", f"to {to}")
    Notifier.mock(session).send(OutgoingMessage(channel="email", recipient_ref=f"officer:{to}",
                                                template="work_order", body=f"Work order for {g.id}: {body.instructions}",
                                                grievance_id=g.id, tier=g.priority.title()))
    announce(session, domain, g, "work_order", tell_citizen=False, officer_id=to)
    session.commit()
    settle(request.app.state.rules, session, g, domain.policy_version)  # a new policy may have moved the case meanwhile
    trigger_notify(request, g.id)
    return {"work_order_id": wo.id, "grievance_id": g.id, "status": g.status}
