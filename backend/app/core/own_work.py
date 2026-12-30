"""What an ordinary officer works on, and whom they may give that work to. Everything else is for supervisors."""
from sqlmodel import Session, select

from app.core import tasks
from app.core.lifecycle import assignment_problem, human_choice_problem
from app.db.models import DepartmentTask, Grievance, StatusEvent, TaskStatus, WorkOrder
from app.domain.models import DomainConfig, Officer


def own_cases(officer_id: str):
    """Condition on Grievance: the officer answers for the case, has a department task in it or an open work order for it."""
    parts = select(DepartmentTask.grievance_id).where((DepartmentTask.officer_id == officer_id) | (DepartmentTask.escalated_to == officer_id))
    orders = select(WorkOrder.grievance_id).where(WorkOrder.officer_id == officer_id, WorkOrder.ended_at.is_(None))
    return (Grievance.officer_id == officer_id) | Grievance.id.in_(parts) | Grievance.id.in_(orders)


ACK = "the officer has seen the complaint"


def acknowledged(events: list[StatusEvent]) -> list[dict]:
    """Which officers said that the case has reached them, in that order."""
    return [{"officer_id": e.user_id, "at": e.at} for e in events if e.note == ACK and e.user_id]


def own_part(session: Session, g: Grievance, me: Officer) -> DepartmentTask | None:
    """The department task this officer still has to do in the case."""
    return session.exec(select(DepartmentTask).where(DepartmentTask.grievance_id == g.id, DepartmentTask.officer_id == me.officer_id,
                                                     DepartmentTask.status != TaskStatus.COMPLETED).order_by(DepartmentTask.number)).first()


def order_problem(session: Session, domain: DomainConfig, g: Grievance, me: Officer, officer_id: str) -> tuple[int, str] | None:
    """Why this officer cannot send a work order for the case to `officer_id`, as (HTTP status, reason).

    A work order never changes who answers for the case (RULE-8: that needs a supervisor). So an ordinary officer may give
    their work to any qualified officer of their department who is not above them, also from another taluka."""
    cat = domain.rule(g.category_id, g.taluka)
    if cat is None:
        return 409, "set a category before issuing a work order"
    if me.level >= 2:
        problem = human_choice_problem(domain, officer_id, cat, g.taluka, True)
        return (400, problem) if problem else None
    owner, part = me.officer_id == g.officer_id, own_part(session, g, me)
    if not owner and part is None:
        return 403, "only the officer of this case or a supervisor can give its work to somebody"
    if officer_id == me.officer_id:
        return None
    if g.sensitive or g.identity_hiding:
        return 403, "a confidential case is given to somebody else only by a supervisor"
    to = domain.officers.get(officer_id)
    if to is not None and to.level > me.level:
        return 400, "work is not given to a higher officer"
    problem = assignment_problem(to, cat, None) if owner else tasks.officer_problem(domain, officer_id, part.department_id, part.category_id, None, False)
    return (400, problem) if problem else None
