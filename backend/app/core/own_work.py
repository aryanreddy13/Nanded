"""What a department works on. Everything else is for the supervisor."""
from sqlmodel import Session, select

from app.db.models import DepartmentTask, Grievance, StatusEvent, TaskStatus, WorkOrder
from app.domain.models import Officer


def own_cases(officer_id: str):
    """Condition on Grievance: the department answers for the case, has a task in it or an open work order for it."""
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


def involved(session: Session, g: Grievance, me: Officer) -> bool:
    """Whether this login may open the case at all: the supervisor, or a department that has the case or a part of its work."""
    return me.level >= 2 or me.officer_id == g.officer_id or session.exec(select(Grievance.id).where(Grievance.id == g.id, own_cases(me.officer_id))).first() is not None
