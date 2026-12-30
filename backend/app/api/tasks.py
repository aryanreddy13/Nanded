"""Department tasks (Extension 03). Supervisors plan; the officer of a task works on it; the designated senior officer
ends a hand-off loop. The rules live in app/core/tasks.py."""
import json
import mimetypes
from datetime import datetime
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, Form, HTTPException, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, field_validator
from sqlmodel import Session, select

from app.api.deps import approver, get_domain, get_session, get_settings_dep, is_supervisor, require_officer
from app.api.grievances import _load, _now, can_see
from app.core import citizen_photos, tasks as core
from app.core.models import evidence
from app.core.policy.engine import ActionKind, PolicyContext, ProposedAction, evaluate
from app.core.relevance import suggest
from app.db.models import DepartmentTask, Grievance, TaskEvent, TaskEvidence, TaskStatus as T, TaskTransfer
from app.domain.models import DomainConfig, Officer
from app.jobs.watchdog import open_load
from app.notify.graph import trigger_notify
from app.privacy.redact import redact
from app.rules.questions import department_names

router = APIRouter(prefix="/api", tags=["department tasks"])


def _supervisor(me: Officer) -> None:
    if not is_supervisor(me):
        raise HTTPException(403, {"rule_id": "RULE-8", "message": "a supervisor plans and assigns department tasks"})


def _may_transfer(domain: DomainConfig, t: DepartmentTask, me: Officer) -> bool:
    return is_supervisor(me) or (not domain.require_supervisor_for_reassign and me.officer_id == t.officer_id)


def _allowed(session: Session, domain: DomainConfig, g: Grievance, t: DepartmentTask, me: Officer) -> list[str]:
    """What this officer may do with the task now, for the buttons. Every request is checked again."""
    if t.kind == core.INSPECTION or t.status == T.COMPLETED or (g.status in core.FINISHED and t.kind != core.PREVENTIVE):
        return []
    if t.status == T.ESCALATED:
        return ["resolve"] if core.may_decide(session, domain, t, me) else []
    works = me.officer_id == t.officer_id or is_supervisor(me)
    return [a for a, yes in (("start", works and t.status == T.READY), ("complete", works and t.status == T.IN_PROGRESS), ("progress", works),
                             ("transfer", _may_transfer(domain, t, me)), ("edit", is_supervisor(me))) if yes]


def _late(t: DepartmentTask, now: datetime) -> bool:
    return core._aware(t.due_at) < (core._aware(t.completed_at) if t.completed_at else now)


def _names(domain: DomainConfig, department_id: str) -> dict[str, str]:
    return department_names(domain, department_id) or dict.fromkeys(("en", "hi", "mr"), department_id)


def _row(domain: DomainConfig, g: Grievance, t: DepartmentTask, now: datetime) -> dict:
    cat, who = domain.categories.get(t.category_id), domain.officers.get(t.officer_id or "")
    return {"id": t.id, "grievance_id": t.grievance_id, "number": t.number, "category_id": t.category_id, "work": (cat.subcategory or cat.category) if cat else t.category_id,
            "department_id": t.department_id, "department_name": _names(domain, t.department_id), "officer_id": t.officer_id, "officer_name": who.name if who else None,
            "description": t.description, "status": t.status, "mandatory": t.mandatory, "primary": t.primary, "kind": t.kind, "version": t.version, "created_at": t.created_at,
            "due_at": t.due_at, "overdue": _late(t, now), "started_at": t.started_at, "completed_at": t.completed_at, "escalated_to": t.escalated_to,
            "escalated_at": t.escalated_at, "escalation_reason": t.escalation_reason, "case_status": g.status, "priority": g.priority}


def _board(session: Session, domain: DomainConfig, g: Grievance, me: Officer, now: datetime) -> dict:
    tasks = core.of_case(session, g.id)
    by_id, needs = {t.id: t for t in tasks}, core.links(session, g.id)
    full = can_see(g, me)
    if not full and not any(me.officer_id in (t.officer_id, t.escalated_to) for t in tasks):
        raise HTTPException(403, "this case is confidential")
    order = core.waves({t.id: needs.get(t.id, set()) for t in tasks})
    events: dict[str, list] = {}
    moves: dict[str, list] = {}
    for e in session.exec(select(TaskEvent).where(TaskEvent.grievance_id == g.id).order_by(TaskEvent.id)):
        events.setdefault(e.task_id, []).append({"kind": e.kind, "from": e.from_status, "to": e.to_status, "actor": e.actor, "by": e.user_id, "note": e.note, "progress": e.progress, "finding": e.finding,
                                                 "photo": e.photo_id, "at": e.at})
    for m in session.exec(select(TaskTransfer).where(TaskTransfer.grievance_id == g.id).order_by(TaskTransfer.id)):
        moves.setdefault(m.task_id, []).append(m.model_dump(exclude={"task_id", "grievance_id", "case_event_id"}))
    out = []
    for t in tasks:
        mine = full or me.officer_id in (t.officer_id, t.escalated_to)
        rule = domain.rule(t.category_id, g.taluka)
        row = {**_row(domain, g, t, now), "wave": order[t.id], "after": sorted(needs.get(t.id, ())), "relevance": json.loads(t.relevance_json) if t.relevance_json else None,
               "waiting_for": [{"id": p, "department_id": by_id[p].department_id, "department_name": _names(domain, by_id[p].department_id), "status": by_id[p].status}
                               for p in sorted(needs.get(t.id, ())) if by_id[p].status != T.COMPLETED],
               "transfers": moves.get(t.id, []) if mine else [], "history": events.get(t.id, []) if mine else [], "can": _allowed(session, domain, g, t, me) if mine else [],
               # what the policy in force says today, when it names another department and nobody handed the task over
               "policy_department": _names(domain, rule.responsible_department_id) if rule and t.id not in moves and t.status not in (T.COMPLETED, T.ESCALATED)
               and rule.responsible_department_id != t.department_id else None}
        out.append(row if mine else {**row, "description": None, "escalation_reason": None})
    left = [t.id for t in tasks if t.mandatory and t.status != T.COMPLETED]
    return {"grievance_id": g.id, "case_status": g.status, "department_id": g.department_id, "tasks": out, "open_mandatory": left, "ready_to_close": not left,
            "departments": [{"department_id": d.department_id, "name": d.department_name} for d in domain.departments.values()],
            "finding_kinds": domain.tasks.finding_kinds, "can_plan": is_supervisor(me) and g.status in core.PLANNABLE and g.category_id is not None}


@router.get("/grievances/{gid}/tasks")
def board(gid: str, request: Request, me: Officer = Depends(require_officer), session: Session = Depends(get_session), domain: DomainConfig = Depends(get_domain)) -> dict:
    return _board(session, domain, _load(session, gid), me, _now(request))


@router.get("/grievances/{gid}/tasks/suggestion")
def suggestion(gid: str, me: Officer = Depends(require_officer), session: Session = Depends(get_session), domain: DomainConfig = Depends(get_domain)) -> dict:
    """Departments this complaint seems to concern. Changes nothing; the scores are kept with the plan a person makes."""
    g = _load(session, gid)
    if not can_see(g, me):
        raise HTTPException(403, "this case is confidential")
    kinds = [{"category_id": c.category_id, "work": c.subcategory or c.category, "department_id": (r := domain.rule(c.category_id, g.taluka)).responsible_department_id,
              "department_name": r.responsible_department, "sla_days": r.sla_days} for c in domain.categories.values() if not c.sensitive or c.category_id == g.category_id]
    return {"grievance_id": g.id, "departments": suggest(session, domain, g), "kinds": kinds, "weights": domain.tasks.weights.model_dump(), "label": "recommendation"}


@router.get("/tasks")
def all_tasks(request: Request, mine: bool = False, status: T | None = None, limit: int = 500, me: Officer = Depends(require_officer),
              session: Session = Depends(get_session), domain: DomainConfig = Depends(get_domain)) -> list[dict]:
    """Tasks of all open cases, those that need somebody first. An ordinary officer gets the own ones."""
    q = select(DepartmentTask, Grievance).join(Grievance, Grievance.id == DepartmentTask.grievance_id).where(Grievance.domain == domain.name, Grievance.status.not_in(core.FINISHED)
                                                                                                                        | (DepartmentTask.kind.is_not(None) & (DepartmentTask.status != T.COMPLETED)))
    if mine or not is_supervisor(me):
        q = q.where((DepartmentTask.officer_id == me.officer_id) | (DepartmentTask.escalated_to == me.officer_id))
    if status:
        q = q.where(DepartmentTask.status == status)
    rows, now = session.exec(q).all(), _now(request)
    needs: dict[str, dict[str, set[str]]] = {gid: core.links(session, gid) for gid in {g.id for _, g in rows}}
    state = {t.id: t for gid in needs for t in core.of_case(session, gid)}
    rank = [T.ESCALATED, T.PENDING, T.READY, T.IN_PROGRESS, T.BLOCKED, T.COMPLETED]
    out = []
    for t, g in sorted(rows, key=lambda r: (rank.index(r[0].status), r[0].due_at, r[0].id))[:max(1, min(limit, 1000))]:
        seen = can_see(g, me) or me.officer_id in (t.officer_id, t.escalated_to)
        out.append({**_row(domain, g, t, now), **({} if seen else {"description": None, "escalation_reason": None}),
                    "waiting_for": [{"id": p, "department_id": state[p].department_id, "department_name": _names(domain, state[p].department_id), "status": state[p].status}
                                    for p in sorted(needs[g.id].get(t.id, ())) if state[p].status != T.COMPLETED],
                    "transfers": len(session.exec(select(TaskTransfer.id).where(TaskTransfer.task_id == t.id, TaskTransfer.outcome != "stopped")).all())})
    return out


@router.get("/tasks/{task_id}/assignees")
def task_assignees(task_id: str, department_id: str | None = None, me: Officer = Depends(require_officer), session: Session = Depends(get_session),
                   domain: DomainConfig = Depends(get_domain)) -> list[dict]:
    """Who in this department (without one: the task's own) can take the task, least loaded first."""
    t = session.get(DepartmentTask, task_id)
    if t is None:
        raise HTTPException(404, "task not found")
    g, load = _load(session, t.grievance_id), open_load(session)
    fit = [o for o in domain.officers.values() if core.officer_problem(domain, o.officer_id, department_id or t.department_id, t.category_id, g.taluka, is_supervisor(me)) is None]
    return [{"officer_id": o.officer_id, "name": o.name, "level": o.level, "open": load.get(o.officer_id, 0), "max_load": o.max_load}
            for o in sorted(fit, key=lambda o: (load.get(o.officer_id, 0) / (o.max_load or 1), o.level, o.officer_id))]


class _Text(BaseModel):
    @field_validator("description", "reason", "findings", "note", check_fields=False)
    @classmethod
    def _clean(cls, v: str | None) -> str | None:
        """People write phone numbers and names into notes; they are masked before anything is stored (RULE-6)."""
        return redact(v.strip()).text if v and v.strip() else None


class TaskIn(_Text):
    key: str = Field(min_length=1, max_length=40)
    category_id: str = Field(min_length=1, max_length=20)
    description: str = Field(min_length=5, max_length=500)
    department_id: str | None = Field(default=None, max_length=20)
    officer_id: str | None = Field(default=None, max_length=20)
    mandatory: bool = True
    after: list[str] = Field(default=[], max_length=20)
    due_at: datetime | None = None


class PlanIn(BaseModel):
    request_id: str = Field(min_length=8, max_length=80)
    seen: int = Field(default=0, ge=0)  # how many tasks the case had when the plan was written
    tasks: list[TaskIn] = Field(min_length=1, max_length=20)


class ChangeIn(_Text):
    request_id: str = Field(min_length=8, max_length=80)  # the same for a repeated request
    version: int = Field(ge=1)  # of the task as the person saw it


class EditIn(ChangeIn):
    reason: str = Field(min_length=5, max_length=500)
    officer_id: str | None = Field(default=None, max_length=20)
    description: str | None = Field(default=None, min_length=5, max_length=500)
    mandatory: bool | None = None
    due_at: datetime | None = None
    after: list[str] | None = Field(default=None, max_length=20)


class StepIn(ChangeIn):
    status: Literal["IN_PROGRESS", "COMPLETED"]
    note: str | None = Field(default=None, max_length=1000)


class ProgressIn(ChangeIn):
    note: str = Field(min_length=3, max_length=1000)
    finding: str | None = Field(default=None, max_length=30)  # the kind of finding; without one it is a remark


class TransferIn(ChangeIn):
    to_department_id: str = Field(min_length=1, max_length=20)
    officer_id: str | None = Field(default=None, max_length=20)
    reason: str = Field(min_length=5, max_length=500)
    findings: str | None = Field(default=None, max_length=1000)
    finding: str | None = Field(default=None, max_length=30)


class ResolveIn(ChangeIn):
    department_id: str = Field(min_length=1, max_length=20)
    officer_id: str | None = Field(default=None, max_length=20)
    note: str = Field(min_length=5, max_length=500)


def _once(request: Request, session: Session, domain: DomainConfig, *args) -> tuple[str, bool]:
    """core.once; when a policy update came into force since the request read the rules, once more under the new ones."""
    try:
        return core.once(session, domain, *args)
    except core.TaskError as e:
        if e.detail["code"] != "policy_changed":
            raise
        return core.once(session, request.app.state.rules.current(), *args)


def _done(request: Request, session: Session, gid: str, me: Officer, result: tuple[str, bool]) -> dict:
    trigger_notify(request, gid)
    session.expire_all()
    domain = request.app.state.rules.current()
    return {"outcome": result[0], "repeated": result[1], **_board(session, domain, _load(session, gid), me, _now(request))}


def _store(settings) -> Path:
    return settings.evidence_dir or settings.repo_root / "data" / "evidence"


def _find(session: Session, task_id: str) -> DepartmentTask:
    t = session.get(DepartmentTask, task_id)
    if t is None:
        raise HTTPException(404, "task not found")
    return t


def _works(t: DepartmentTask, me: Officer) -> None:
    if me.officer_id != t.officer_id and not is_supervisor(me):
        raise HTTPException(403, {"rule_id": "RULE-8", "message": "only the officer of this task or a supervisor can do this"})


def _run(request: Request, session: Session, domain: DomainConfig, me: Officer, t: DepartmentTask, body: ChangeIn, what: str, work, load=None) -> dict:
    gid = t.grievance_id
    result = _once(request, session, domain, me.officer_id, body.request_id, {"what": what, "task": t.id, **body.model_dump(exclude={"request_id"}, mode="json")}, work, _now(request), load)
    return _done(request, session, gid, me, result)


@router.post("/grievances/{gid}/tasks", status_code=201)
def make_plan(gid: str, body: PlanIn, request: Request, me: Officer = Depends(require_officer), session: Session = Depends(get_session),
              domain: DomainConfig = Depends(get_domain)) -> dict:
    """A supervisor gives departments their part of a case, all of it or nothing. The case itself stays one."""
    _supervisor(me)
    g = _load(session, gid)
    scores = suggest(session, domain, g) if g.category_id else []
    items = [core.NewTask(**i.model_dump()) for i in body.tasks]
    result = _once(request, session, domain, me.officer_id, body.request_id, {"what": "plan", "case": gid, **body.model_dump(exclude={"request_id"}, mode="json")},
                       lambda ch: core.create(ch, gid, items, scores, body.seen), _now(request), open_load)
    return _done(request, session, gid, me, result)


@router.patch("/tasks/{task_id}")
def edit_task(task_id: str, body: EditIn, request: Request, me: Officer = Depends(require_officer), session: Session = Depends(get_session),
              domain: DomainConfig = Depends(get_domain)) -> dict:
    _supervisor(me)
    change = body.model_dump(exclude={"request_id", "version", "reason"})
    return _run(request, session, domain, me, _find(session, task_id), body, "edit", lambda ch: core.edit(ch, task_id, body.version, body.reason, change), open_load)


@router.post("/tasks/{task_id}/status")
def step(task_id: str, body: StepIn, request: Request, me: Officer = Depends(require_officer), session: Session = Depends(get_session),
         domain: DomainConfig = Depends(get_domain)) -> dict:
    t = _find(session, task_id)
    _works(t, me)
    return _run(request, session, domain, me, t, body, "status", lambda ch: core.set_status(ch, task_id, body.version, body.status, body.note))


@router.post("/tasks/{task_id}/progress")
def progress(task_id: str, body: ProgressIn, request: Request, me: Officer = Depends(require_officer), session: Session = Depends(get_session),
             domain: DomainConfig = Depends(get_domain)) -> dict:
    t = _find(session, task_id)
    _works(t, me)
    return _run(request, session, domain, me, t, body, "progress", lambda ch: core.add_progress(ch, task_id, body.version, body.note, body.finding))


@router.post("/tasks/{task_id}/evidence")
async def add_photo(task_id: str, request: Request, file: UploadFile, request_id: str = Form(min_length=8, max_length=80), version: int = Form(ge=1),
                    note: str | None = Form(default=None, max_length=500), me: Officer = Depends(require_officer), session: Session = Depends(get_session),
                    domain: DomainConfig = Depends(get_domain), settings=Depends(get_settings_dep)) -> dict:
    """A photo from the spot. Whether it is new is a comparison of pictures, a recommendation (RULE-7); people see it."""
    t = _find(session, task_id)
    _works(t, me)
    data = await file.read(evidence.MAX_BYTES + 1)
    if len(data) > evidence.MAX_BYTES:
        raise HTTPException(413, "photo too large")
    said, name = redact(note.strip()).text if note and note.strip() else None, file.filename or ""

    def work() -> dict:
        phash, sha256 = evidence.image_dhash(data), evidence.sha256_bytes(data)
        if phash is None:
            raise HTTPException(422, "this file is not a photo that can be read")
        gid = t.grievance_id
        of_citizen = [p for x in citizen_photos.of_case(session, gid) if (f := citizen_photos.file_of(session, settings, gid, x.id)) and (p := evidence.image_dhash(f.read_bytes()))]
        result = _once(request, session, domain, me.officer_id, request_id, {"what": "photo", "task": task_id, "version": version, "note": said, "sha256": sha256},
                       lambda ch: core.add_evidence(ch, task_id, version, said, sha256, phash, of_citizen, lambda: evidence.store(_store(settings), gid, name, data)), _now(request))
        return _done(request, session, gid, me, result)

    return await run_in_threadpool(work)


@router.get("/tasks/{task_id}/evidence/{evidence_id}")
def photo(task_id: str, evidence_id: int, me: Officer = Depends(require_officer), session: Session = Depends(get_session), settings=Depends(get_settings_dep)) -> FileResponse:
    e, t = session.get(TaskEvidence, evidence_id), session.get(DepartmentTask, task_id)
    mine = e is not None and t is not None and e.task_id == t.id and (can_see(_load(session, t.grievance_id), me) or me.officer_id in (t.officer_id, t.escalated_to))
    path = evidence.find_file(_store(settings), t.grievance_id, e.sha256) if mine else None
    if path is None:
        raise HTTPException(404, "file not found")
    return FileResponse(path, media_type=mimetypes.types_map.get(path.suffix) if path.suffix in evidence.ALLOWED_SUFFIXES else "application/octet-stream",
                        headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})


@router.post("/tasks/{task_id}/transfer")
def transfer(task_id: str, body: TransferIn, request: Request, me: Officer = Depends(require_officer), session: Session = Depends(get_session),
             domain: DomainConfig = Depends(get_domain)) -> dict:
    """Hand a task to another department. `outcome` is "escalated" when it only goes round: then it was not moved."""
    t = _find(session, task_id)
    g = _load(session, t.grievance_id)
    if not is_supervisor(me) and me.officer_id != t.officer_id:
        raise HTTPException(403, {"rule_id": "RULE-8", "message": "only the officer of this task or a supervisor can hand it over"})
    if cat := domain.rule(g.category_id, g.taluka):
        ruling = evaluate(ProposedAction(kind=ActionKind.REASSIGN, actor="HUMAN", grievance_id=g.id, target_id=body.to_department_id, approved_by=approver(me)),
                          PolicyContext(category=cat, status=g.status, require_supervisor_for_reassign=domain.require_supervisor_for_reassign))
        if not ruling.allowed:
            raise HTTPException(403, {"rule_id": ruling.rule_id, "reason": ruling.reason})
    return _run(request, session, domain, me, t, body, "transfer",
                lambda ch: core.transfer(ch, task_id, body.version, body.to_department_id, body.officer_id, body.reason, body.findings, body.finding), open_load)


@router.post("/tasks/{task_id}/resolve")
def resolve(task_id: str, body: ResolveIn, request: Request, me: Officer = Depends(require_officer), session: Session = Depends(get_session),
            domain: DomainConfig = Depends(get_domain)) -> dict:
    """The designated senior officer decides who does a task that went round in circles."""
    t = _find(session, task_id)
    if t.status == T.ESCALATED and not core.may_decide(session, domain, t, me):
        raise HTTPException(403, {"rule_id": "RULE-8", "message": f"{t.escalated_to or 'a supervisor who is not involved'} decides about this task"})
    return _run(request, session, domain, me, t, body, "resolve", lambda ch: core.decide(ch, me, task_id, body.version, body.department_id, body.officer_id, body.note), open_load)
