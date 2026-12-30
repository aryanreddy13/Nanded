from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlmodel import Session

from app.api.deps import get_domain, get_session, require_officer
from app.api.human import log_human, set_status
from app.core.own_work import order_problem
from app.db.models import Grievance, GrievanceStatus, WorkOrder
from app.domain.models import DomainConfig, Officer
from app.jobs.watchdog import open_load
from app.notify.channels import Notifier, OutgoingMessage
from app.notify.graph import trigger_notify
from app.notify.updates import announce
from app.rules.activate import settle

router = APIRouter(prefix="/api/work-orders", tags=["work_orders"])


class WorkOrderIn(BaseModel):
    grievance_id: str = Field(min_length=1)
    officer_id: str = Field(min_length=1)
    instructions: str = Field(min_length=1, max_length=2000)


@router.get("/officers")
def who(grievance_id: str, me: Officer = Depends(require_officer), session: Session = Depends(get_session), domain: DomainConfig = Depends(get_domain)) -> list[dict]:
    """Whom the logged-in officer can send a work order for this case: themselves first, then the least loaded."""
    g = session.get(Grievance, grievance_id)
    if g is None:
        raise HTTPException(404, "grievance not found")
    load = open_load(session)
    fit = [o for o in domain.officers.values() if order_problem(session, domain, g, me, o.officer_id) is None]
    return [{"officer_id": o.officer_id, "name": o.name, "level": o.level, "open": load.get(o.officer_id, 0), "max_load": o.max_load,
             "covers": g.taluka in o.jurisdiction_talukas}
            for o in sorted(fit, key=lambda o: (o.officer_id != me.officer_id, load.get(o.officer_id, 0) / (o.max_load or 1), o.officer_id))]


@router.post("", status_code=201)
def create_work_order(body: WorkOrderIn, request: Request, me: Officer = Depends(require_officer),
                      session: Session = Depends(get_session), domain: DomainConfig = Depends(get_domain)) -> dict:
    user = me.officer_id
    g = session.get(Grievance, body.grievance_id)
    if g is None:
        raise HTTPException(404, "grievance not found")
    if problem := order_problem(session, domain, g, me, body.officer_id):
        raise HTTPException(*problem)
    wo = WorkOrder(grievance_id=g.id, officer_id=body.officer_id, instructions=body.instructions, created_by=user)
    session.add(wo)
    started = g.status == GrievanceStatus.ASSIGNED
    if started:
        set_status(session, g, GrievanceStatus.IN_PROGRESS, user, "work order issued")
    log_human(session, user, "work_order", g.id, "WORK_ORDER", f"to {body.officer_id}")
    Notifier.mock(session).send(OutgoingMessage(channel="email", recipient_ref=f"officer:{body.officer_id}",
                                                template="work_order", body=f"Work order for {g.id}: {body.instructions}",
                                                grievance_id=g.id, tier=g.priority.title()))
    announce(session, domain, g, "work_order", tell_citizen=started, officer_id=body.officer_id)
    session.commit()
    settle(request.app.state.rules, session, g, domain.policy_version)  # a new policy may have moved the case meanwhile
    trigger_notify(request, g.id)
    return {"work_order_id": wo.id, "grievance_id": g.id, "status": g.status}
