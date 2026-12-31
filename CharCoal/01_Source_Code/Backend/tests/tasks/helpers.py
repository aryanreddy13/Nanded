"""The burst pipeline of the brief: Water Supply repairs it, Electricity checks the streetlight at the same time, and
Public Works repairs the road once the water is off."""
from uuid import uuid4

from sqlmodel import Session

from app.db.models import DepartmentTask, OutboxMessage, TaskDependency, TaskTransfer
from tests.auth import auth
from tests.rules.helpers import add_case, rows

GID = "NND-2026-000900"
WATER, LIGHT, ROAD = f"{GID}-T1", f"{GID}-T2", f"{GID}-T3"
TEXT = "The water pipeline burst and damaged the road. The streetlight beside it is not working."
SENIOR = "SUPERVISOR"  # head of the coordination cell
NEW = "Inspected the site: the cable runs under the culvert of the other department."


def burst(app, gid=GID, **more):
    return add_case(app, gid, category_id="C003", officer="D002", **{"description": TEXT, "description_redacted": TEXT, "english_text": TEXT, **more})


def rid() -> str:
    return uuid4().hex


def items(road_after=("water",)):
    return [{"key": "water", "category_id": "C003", "description": "Repair the burst pipeline"},
            {"key": "light", "category_id": "C009", "description": "Inspect the streetlight"},
            {"key": "road", "category_id": "C001", "description": "Repair the damaged road", "after": list(road_after)}]


def plan(c, gid=GID, tasks=None, request_id=None, **kw):
    return c.post(f"/api/grievances/{gid}/tasks", json={"request_id": request_id or rid(), "tasks": tasks or items()}, **kw)


def board(c, gid=GID, officer="SUPERVISOR") -> dict:
    r = c.get(f"/api/grievances/{gid}/tasks", headers=auth(officer))
    assert r.status_code == 200, r.text
    return r.json()


def task(c, tid) -> dict:
    return next(t for t in board(c, tid.rsplit("-T", 1)[0])["tasks"] if t["id"] == tid)


def act(c, tid, what, officer="SUPERVISOR", request_id=None, version=None, **body):
    body = {"request_id": request_id or rid(), "version": version if version is not None else task(c, tid)["version"], **body}
    return c.post(f"/api/tasks/{tid}/{what}", json=body, headers=auth(officer))


def ok(r) -> dict:
    assert r.status_code in (200, 201), r.text
    return r.json()


def finish(c, tid):
    who = task(c, tid)["officer_id"]
    if task(c, tid)["status"] == "READY":
        ok(act(c, tid, "status", who, status="IN_PROGRESS"))
    return ok(act(c, tid, "status", who, status="COMPLETED", note="Work finished and checked on the spot"))


def move(c, tid, to, findings=None, officer="SUPERVISOR", finding=None, **more):
    return act(c, tid, "transfer", officer, to_department_id=to, reason="This does not belong to us", findings=findings, finding=finding, **more)


def mails(app, template, gid=GID) -> list[OutboxMessage]:
    return rows(app, OutboxMessage, template=template, grievance_id=gid)


def status_of(c, *ids) -> list[str]:
    all_ = {t["id"]: t["status"] for t in board(c, ids[0].rsplit("-T", 1)[0])["tasks"]}
    return [all_[i] for i in ids]


__all__ = ["DepartmentTask", "Session", "TaskDependency", "TaskTransfer", "rows"]
