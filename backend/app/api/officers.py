from fastapi import APIRouter, Depends
from sqlmodel import Session, func, select

from app.api.deps import get_domain, get_session, require_officer
from app.db.models import Grievance, GrievanceStatus
from app.domain.models import DomainConfig

router = APIRouter(prefix="/api/officers", tags=["officers"], dependencies=[Depends(require_officer)])
OPEN = (GrievanceStatus.ASSIGNED, GrievanceStatus.IN_PROGRESS, GrievanceStatus.REOPENED)


def open_load(session: Session) -> dict[str, int]:
    return dict(session.exec(
        select(Grievance.officer_id, func.count()).where(Grievance.officer_id.is_not(None), Grievance.status.in_(OPEN))
        .group_by(Grievance.officer_id)).all())


@router.get("/workload")
def workload(session: Session = Depends(get_session), domain: DomainConfig = Depends(get_domain)) -> list[dict]:
    counts = open_load(session)
    return [{"officer_id": o.officer_id, "name": o.name, "department_id": o.department_id, "level": o.level,
             "open": counts.get(o.officer_id, 0), "max_load": o.max_load}
            for o in sorted(domain.officers.values(), key=lambda o: o.officer_id)]
