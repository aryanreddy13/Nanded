from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Request
from sqlmodel import Session, func, select

from app.api.deps import get_domain, get_session, is_supervisor, require_officer
from app.db.models import (
    CycleState,
    DepartmentTask,
    Grievance,
    GrievanceStatus,
    InspectionRecommendation,
    OutboxMessage,
    StatusEvent,
    TaskStatus,
    VerificationCycle,
)
from app.domain.models import DomainConfig, Officer
from app.jobs.watchdog import open_load

router = APIRouter(prefix="/api/officers", tags=["officers"], dependencies=[Depends(require_officer)])
TASKS = ("assigned", "work_order", "task_assigned", "task_transferred", "task_ready", "task_loop")  # messages that bring an officer new work


def _aware(t: datetime) -> datetime:
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


@router.get("/me/overview")
def my_overview(
    request: Request,
    me: Officer = Depends(require_officer),
    session: Session = Depends(get_session),
    domain: DomainConfig = Depends(get_domain),
) -> dict:
    """Personalized Officer Workspace overview: identity, dept-scoped counts, priority queue, and recent activity."""
    clock = getattr(request.app.state, "clock", None)
    now = clock.now() if clock else datetime.now(timezone.utc)
    sup = is_supervisor(me)
    dep = domain.departments.get(me.department_id)

    all_tasks = list(session.exec(select(DepartmentTask)))
    dept_tasks = all_tasks if sup else [t for t in all_tasks if t.department_id == me.department_id or t.officer_id == me.officer_id]
    shared_gids = {t.grievance_id for t in dept_tasks}

    all_cases = list(session.exec(select(Grievance)))
    cases = all_cases if sup else [
        g for g in all_cases
        if g.department_id == me.department_id or g.officer_id == me.officer_id or g.id in shared_gids
    ]
    case_map = {g.id: g for g in cases}
    case_ids = set(case_map)

    cycles = [
        c for c in session.exec(select(VerificationCycle)).all()
        if c.grievance_id in case_ids
    ]
    latest_cycle_by_gid: dict[str, VerificationCycle] = {}
    for c in sorted(cycles, key=lambda x: x.number):
        latest_cycle_by_gid[c.grievance_id] = c

    insp_q = select(InspectionRecommendation).where(InspectionRecommendation.status == "pending")
    if not sup:
        insp_q = insp_q.where(InspectionRecommendation.department_id == me.department_id)
    pending_inspections = list(session.exec(insp_q).all())

    pending_tasks = [t for t in dept_tasks if t.status in (TaskStatus.PENDING.value, TaskStatus.READY.value)]
    in_prog_tasks = [t for t in dept_tasks if t.status == TaskStatus.IN_PROGRESS.value]
    blocked_tasks = [t for t in dept_tasks if t.status == TaskStatus.BLOCKED.value]
    overdue_tasks = [t for t in dept_tasks if t.status != TaskStatus.COMPLETED.value and _aware(t.due_at) < now]

    awaiting_citizen = [
        c for c in latest_cycle_by_gid.values()
        if c.state == CycleState.AWAITING_CITIZEN_CONFIRMATION.value
    ]
    awaiting_verification = [
        c for c in latest_cycle_by_gid.values()
        if c.state in (
            CycleState.VERIFICATION_REQUIRED.value,
            CycleState.CITIZEN_UNRESPONSIVE.value,
            CycleState.FIELD_VERIFICATION.value,
        )
    ]

    priority_queue: list[dict] = []
    for t in overdue_tasks[:10]:
        g = case_map.get(t.grievance_id)
        priority_queue.append({
            "kind": "overdue_task",
            "urgency": 1,
            "grievance_id": t.grievance_id,
            "category_id": t.category_id,
            "location": g.taluka if g else None,
            "priority": g.priority if g else "HIGH",
            "status": t.status,
            "due_at": t.due_at,
            "action": f"Overdue task {t.id} needs completion",
            "department_id": t.department_id,
        })
    for c in latest_cycle_by_gid.values():
        g = case_map.get(c.grievance_id)
        if g is None:
            continue
        if c.state == CycleState.CITIZEN_REJECTED.value:
            priority_queue.append({
                "kind": "citizen_rejected",
                "urgency": 2,
                "grievance_id": g.id,
                "category_id": g.category_id,
                "location": g.taluka,
                "priority": g.priority,
                "status": g.status.value,
                "due_at": g.rework_due_at or g.due_at,
                "action": "Citizen rejected resolution — rework required",
                "department_id": g.department_id,
            })
        elif c.state in (CycleState.VERIFICATION_REQUIRED.value, CycleState.CITIZEN_UNRESPONSIVE.value):
            priority_queue.append({
                "kind": "verification_required",
                "urgency": 3,
                "grievance_id": g.id,
                "category_id": g.category_id,
                "location": g.taluka,
                "priority": g.priority,
                "status": c.state,
                "due_at": g.due_at,
                "action": "Needs supervisor/field verification",
                "department_id": g.department_id,
            })
    for g in cases:
        if g.status in (GrievanceStatus.SUBMITTED, GrievanceStatus.HUMAN_REVIEW) or (g.status == GrievanceStatus.ASSIGNED and g.officer_id == me.officer_id):
            priority_queue.append({
                "kind": "new_grievance",
                "urgency": 4,
                "grievance_id": g.id,
                "category_id": g.category_id,
                "location": g.taluka,
                "priority": g.priority,
                "status": g.status.value,
                "due_at": g.due_at,
                "action": "Review and start work on grievance",
                "department_id": g.department_id,
            })
    for t in blocked_tasks[:5]:
        g = case_map.get(t.grievance_id)
        priority_queue.append({
            "kind": "blocked_task",
            "urgency": 5,
            "grievance_id": t.grievance_id,
            "category_id": t.category_id,
            "location": g.taluka if g else None,
            "priority": g.priority if g else "MEDIUM",
            "status": t.status,
            "due_at": t.due_at,
            "action": f"Task {t.id} blocked by prerequisite",
            "department_id": t.department_id,
        })
    priority_queue.sort(key=lambda x: (x["urgency"], str(x.get("due_at") or "")))

    events = []
    for e in session.exec(select(StatusEvent).order_by(StatusEvent.id.desc()).limit(60)).all():
        if e.grievance_id not in case_ids:
            continue
        g = case_map[e.grievance_id]
        events.append({
            "grievance_id": e.grievance_id,
            "to_status": e.to_status,
            "actor": e.actor,
            "note": "Protected case update" if (g.sensitive or g.identity_hiding) else (e.note or "")[:140],
            "at": e.at,
        })
        if len(events) >= 12:
            break

    return {
        "officer": {
            "officer_id": me.officer_id,
            "name": me.name,
            "department_id": me.department_id,
            "department_name": dep.department_name if dep else me.department_id,
            "level": me.level,
            "role": "Supervisor" if sup else "Field Officer",
            "jurisdiction_talukas": me.jurisdiction_talukas,
        },
        "counts": {
            "assigned_grievances": sum(1 for g in cases if g.status != GrievanceStatus.CLOSED),
            "new_attention": sum(1 for g in cases if g.status in (GrievanceStatus.SUBMITTED, GrievanceStatus.HUMAN_REVIEW)),
            "pending_tasks": len(pending_tasks),
            "in_progress_tasks": len(in_prog_tasks),
            "blocked_tasks": len(blocked_tasks),
            "overdue_tasks": len(overdue_tasks),
            "awaiting_citizen_response": len(awaiting_citizen),
            "awaiting_verification": len(awaiting_verification),
            "pending_inspections": len(pending_inspections),
        },
        "priority_queue": priority_queue[:20],
        "recent_activity": events,
    }


@router.get("/workload")
def workload(session: Session = Depends(get_session), domain: DomainConfig = Depends(get_domain)) -> list[dict]:
    counts = open_load(session)
    return [{"officer_id": o.officer_id, "name": o.name, "department_id": o.department_id, "level": o.level,
             "open": counts.get(o.officer_id, 0), "max_load": o.max_load}
            for o in sorted(domain.officers.values(), key=lambda o: o.officer_id)]


@router.get("/me/tasks")
def my_tasks(after: int = 0, me: Officer = Depends(require_officer), session: Session = Depends(get_session)) -> dict:
    """Work given to the logged-in officer since message `after`, the last day only. Asked every few seconds."""
    mine = (OutboxMessage.recipient_ref == f"officer:{me.officer_id}", OutboxMessage.template.in_(TASKS))
    rows = session.exec(select(OutboxMessage).where(*mine, OutboxMessage.id > after, OutboxMessage.created_at >=
                                                    datetime.now(timezone.utc) - timedelta(days=1)).order_by(OutboxMessage.id)).all()
    return {"latest": max(after, session.exec(select(func.max(OutboxMessage.id)).where(*mine)).one() or 0),
            "tasks": [{"id": m.id, "kind": m.template, "grievance_id": m.grievance_id, "at": m.created_at} for m in rows]}
