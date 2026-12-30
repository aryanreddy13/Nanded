"""Department tasks of one grievance (Extension 03): the dependency graph, who does what, hand-offs and loops.

The grievance stays one record with its own number, deadlines and history. Every change here is one transaction with its
audit entries and messages (chain.in_one). A request that arrives twice does nothing the second time (TaskRequest), and
of two people who change the same task at once only the first succeeds (DepartmentTask.version)."""
import hashlib
import json
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from difflib import SequenceMatcher
from graphlib import CycleError, TopologicalSorter
from types import SimpleNamespace

from sqlalchemy import insert, literal, update
from sqlmodel import Session, select

from app.agents.logging import log_ai
from app.core import rework
from app.core.dates import day
from app.core.first_response import by_a_person
from app.core.lifecycle import human_choice_problem, pick_owner
from app.core.relevance import named
from app.db.models import (
    ActivePolicy, Alert, CheckpointFired, DepartmentTask, Evidence, Grievance, GrievanceStatus, StatusEvent, TaskDependency, TaskEvent, TaskEvidence, TaskRequest,
    TaskStatus as T, TaskTransfer,
)
from app.domain.models import DomainConfig, Officer, TaskConfig
from app.evidence.dhash import NEAR_DUPLICATE_BITS, hamming
from app.ledger import chain
from app.ledger.records import HumanRecord
from app.notify.channels import Notifier, OutgoingMessage
from app.rules.questions import department_names

PLANNABLE = (GrievanceStatus.ASSIGNED, GrievanceStatus.IN_PROGRESS, GrievanceStatus.REOPENED)
FINISHED = (GrievanceStatus.PROVISIONALLY_CLOSED, GrievanceStatus.CLOSED)
INSPECTION = "field_verification"  # checks a reported repair (Extension 04) and is answered there
PREVENTIVE = "preventive_inspection"  # looks for the cause of recurring cases (Extension 06), also after they were closed
NEXT = {T.READY: {T.IN_PROGRESS}, T.IN_PROGRESS: {T.COMPLETED}}  # what a person may set; the rest follows from the graph


class TaskError(Exception):
    """A refused change. Nothing of it was kept."""

    def __init__(self, status: int, code: str, message: str, **more):
        super().__init__(message)
        self.status, self.detail = status, {"code": code, "message": message, **more}


def _aware(t: datetime) -> datetime:
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


# ---------------------------------------------------------------- reading

def of_case(session: Session, gid: str) -> list[DepartmentTask]:
    return list(session.exec(select(DepartmentTask).where(DepartmentTask.grievance_id == gid).order_by(DepartmentTask.number)))


def next_number(session: Session, gid: str) -> int:
    return max((t.number for t in of_case(session, gid)), default=0) + 1


def links(session: Session, gid: str) -> dict[str, set[str]]:
    """Task -> the tasks it waits for."""
    out: dict[str, set[str]] = {}
    for d in session.exec(select(TaskDependency).where(TaskDependency.grievance_id == gid)):
        out.setdefault(d.task_id, set()).add(d.prerequisite_id)
    return out


def waves(graph: dict[str, set[str]]) -> dict[str, int]:
    """How many steps come before each task; tasks with the same number can run side by side. Refuses a circle."""
    out: dict[str, int] = {}
    try:
        for t in TopologicalSorter(graph).static_order():
            out[t] = max((out[p] + 1 for p in graph.get(t, ())), default=0)
    except CycleError as e:
        raise TaskError(422, "circle", "these tasks would wait for each other for ever", tasks=list(e.args[1])) from e
    return out


def pending(session: Session, gid: str) -> list[DepartmentTask]:
    """Mandatory tasks that still hold the case open."""
    return list(session.exec(select(DepartmentTask).where(DepartmentTask.grievance_id == gid, DepartmentTask.mandatory.is_(True), DepartmentTask.status != T.COMPLETED)
                             .order_by(DepartmentTask.number), execution_options={"populate_existing": True}))


def hold(session: Session, gid: str) -> None:
    """Take the case until the caller commits: nobody can plan or change a task of it between a look at the tasks and
    what follows from it. Writes nothing new."""
    session.connection().execute(update(Grievance).where(Grievance.id == gid).values(id=gid))


def require_done(session: Session, gid: str, closing: bool = False) -> None:
    """Every way of closing a case passes here; `closing`: the caller closes it in this transaction."""
    if closing:
        hold(session, gid)
    if left := pending(session, gid):
        raise TaskError(409, "tasks_open", f"departments still have work to do: {', '.join(t.id for t in left)}", tasks=[t.id for t in left])


# ---------------------------------------------------------------- one change, once

@dataclass
class Change:
    """What a change needs while it runs."""
    session: Session
    domain: DomainConfig
    record: Callable
    user: str
    now: datetime
    load: dict[str, int] = field(default_factory=dict)

    def human(self, g: Grievance, decision: str, fact: str, said: str | None = None) -> None:
        """Every officer can read the audit log, so what somebody wrote about a confidential case is not repeated there."""
        note = f"{fact}: {said}" if said and not (g.sensitive or g.identity_hiding) else f"{fact} (text kept with the case)" if said else fact
        by_a_person(self.session, g.id, self.user, "department_task", said)
        self.record(HumanRecord(actor="HUMAN", user_id=self.user, timestamp=datetime.now(timezone.utc), tool="department_task", record_id=g.id, decision=decision, note=note))

    def system(self, gid: str, decision: str, summary: str, rule: str | None = None) -> None:
        log_ai(SimpleNamespace(session=self.session, now=lambda: datetime.now(timezone.utc), record=self.record), tool="department_tasks", record_id=gid,
               decision=decision, confidence=1.0, summary=summary, policy_rule=rule)

    def event(self, t: DepartmentTask, kind: str, note: str = "", was: str | None = None, system: bool = False, progress: bool = False,
              finding: str | None = None, photo_id: int | None = None) -> None:
        self.session.add(TaskEvent(task_id=t.id, grievance_id=t.grievance_id, kind=kind, from_status=was, to_status=t.status, note=note, progress=progress, finding=finding,
                                   photo_id=photo_id, at=self.now,
                                   actor="AI_SYSTEM" if system else "HUMAN", user_id=None if system else self.user))

    def tell(self, g: Grievance, recipient: str, template: str, body: str) -> None:
        Notifier.mock(self.session).send(OutgoingMessage(channel="email", recipient_ref=recipient, template=template, body=body, grievance_id=g.id,
                                                         tier=(g.priority or "LOW").title()))


def once(session: Session, domain: DomainConfig, user: str, request_id: str, what: dict, work: Callable[[Change], str], now: datetime,
         load: Callable[[Session], dict[str, int]] | None = None) -> tuple[str, bool]:
    """Carry out `work` and return (its outcome, whether the same request had been carried out before)."""
    key = f"{user}:{request_id}"
    digest = hashlib.sha256(json.dumps(what, sort_keys=True, default=str).encode()).hexdigest()

    def body(record) -> tuple[str, bool]:
        # The first statement writes, so SQLite lets one change in at a time and all that is read below is current.
        fresh = session.connection().execute(insert(TaskRequest).from_select(["key", "digest", "outcome", "at"], select(
            literal(key), literal(digest), literal(""), literal(now, TaskRequest.__table__.c.at.type)).where(
            ~select(TaskRequest.key).where(TaskRequest.key == key).exists())))
        session.expire_all()
        row = session.get(TaskRequest, key)
        if fresh.rowcount != 1:
            if row.digest != digest:
                raise TaskError(409, "request_reused", "this request id was already used for something else")
            return row.outcome, True
        active = session.get(ActivePolicy, domain.name)
        if active is not None and active.version != domain.policy_version:  # an update came into force since the rules were read
            raise TaskError(409, "policy_changed", "the policy was updated at this moment; send this again")
        row.outcome = work(Change(session, domain, record, user, now, load(session) if load else {}))
        session.add(row)
        return row.outcome, False

    return chain.in_one(session, body)


def claim(ch: Change, task_id: str, version: int) -> tuple[DepartmentTask, Grievance]:
    """Take the task for this change. Fails when it changed since the caller saw it."""
    taken = ch.session.connection().execute(update(DepartmentTask).where(DepartmentTask.id == task_id, DepartmentTask.version == version)
                                            .values(version=version + 1))
    t = ch.session.get(DepartmentTask, task_id, populate_existing=True)
    if t is None:
        raise TaskError(404, "not_found", "task not found")
    if taken.rowcount != 1:
        raise TaskError(409, "changed", "somebody changed this task meanwhile; look at it again", version=t.version, task_status=t.status)
    if t.kind == INSPECTION:
        raise TaskError(409, "inspection", "an inspection is answered in the verification of its case")
    return t, ch.session.get(Grievance, t.grievance_id)


def _open_case(g: Grievance | None, t: DepartmentTask | None = None) -> Grievance:
    if g is None:
        raise TaskError(404, "not_found", "grievance not found")
    if g.status in FINISHED and (t is None or t.kind != PREVENTIVE):
        raise TaskError(409, "case_closed", f"case is {g.status}; its tasks are final")
    return g


# ---------------------------------------------------------------- who

def officer_problem(domain: DomainConfig, officer_id: str | None, department_id: str, category_id: str, taluka: str | None, supervisor: bool) -> str | None:
    """RULE-8 for a task: department, place and qualification. Work that is not the department's usual kind has no
    qualification of its own there, so then department and place decide."""
    cat = domain.rule(category_id, taluka)
    if cat is not None and cat.responsible_department_id == department_id:
        return human_choice_problem(domain, officer_id, cat, taluka, supervisor)
    o = domain.officers.get(officer_id or "")
    if o is None:
        return "unknown officer"
    if o.department_id != department_id:
        return f"officer is in {o.department_id}, the task belongs to {department_id}"
    nobody = not any(x.department_id == department_id and taluka in x.jurisdiction_talukas for x in domain.officers.values())
    if taluka and taluka not in o.jurisdiction_talukas and not (supervisor and nobody):
        return f"officer does not cover {taluka}"
    return None


def pick(domain: DomainConfig, department_id: str, category_id: str, taluka: str | None, load: dict[str, int]) -> str | None:
    """The officer who gets a task when nobody was named: as for a case; the head of the department for unusual work."""
    cat = domain.rule(category_id, taluka)
    if cat is not None and cat.responsible_department_id == department_id:
        o = pick_owner(domain, cat, taluka, load)
        return o.officer_id if o else None
    fit = [o for o in domain.officers.values() if officer_problem(domain, o.officer_id, department_id, category_id, taluka, False) is None]
    fit.sort(key=lambda o: (o.level < 2, load.get(o.officer_id, 0) / (o.max_load or 1), o.officer_id))
    return fit[0].officer_id if fit else None


def _owner(ch: Change, wanted: str | None, department_id: str, category_id: str, taluka: str | None) -> str | None:
    if wanted is None:
        return pick(ch.domain, department_id, category_id, taluka, ch.load)
    if problem := officer_problem(ch.domain, wanted, department_id, category_id, taluka, True):
        raise TaskError(400, "officer", problem)
    return wanted


def _follows(g: Grievance, t: DepartmentTask, tasks: list[DepartmentTask]) -> bool:
    """Whether this is the case's own work, done by the case's officer: then it goes along when the case moves. One at a
    time; a finished one leaves the place to the rework."""
    return (t.department_id, t.category_id, t.officer_id) == (g.department_id, g.category_id, g.officer_id) \
        and not any(o.follows_case and o.status != T.COMPLETED and o.id != t.id for o in tasks)


def _department(domain: DomainConfig, department_id: str) -> str:
    if department_id not in domain.departments:
        raise TaskError(422, "department", f"unknown department {department_id}")
    return department_id


def head_of(domain: DomainConfig, department_id: str) -> str:
    o = min((o for o in domain.officers.values() if o.department_id == department_id and o.level >= 2), key=lambda o: (o.level, o.officer_id), default=None)
    return f"officer:{o.officer_id}" if o else f"department:{department_id}:supervisor"


def senior_for(domain: DomainConfig, involved: set[str]) -> Officer | None:
    """Who ends a loop: the officer the configuration names, else the supervisor of the coordination department, else one
    of any department that is not part of it. The level above steps in when a case is handed up (app/core/escalation.py)."""
    if o := domain.officers.get(domain.tasks.senior_officer_id or ""):
        return o
    fit = [o for o in domain.officers.values() if o.level >= 2 and o.department_id not in involved]
    return min(fit, key=lambda o: (o.department_id != domain.coordination_department_id, o.level, o.officer_id), default=None)


def involved_in(session: Session, t: DepartmentTask) -> set[str]:
    return {t.department_id} | {d for x in _since_decision(session, t.id) for d in (x.from_department_id, x.to_department_id)}


def may_decide(session: Session, domain: DomainConfig, t: DepartmentTask, me: Officer) -> bool:
    """The designated officer, or one of a higher level. If nobody is designated any more: a supervisor who is not involved."""
    chosen = domain.officers.get(t.escalated_to or "")
    if chosen is not None:
        return me.officer_id == chosen.officer_id or me.level > chosen.level
    return me.level >= 2 and me.department_id not in involved_in(session, t)


# ---------------------------------------------------------------- states

def _state(t: DepartmentTask, needs: set[str], by_id: dict[str, DepartmentTask]) -> str:
    """Where a task that has not started stands."""
    if any(by_id[p].status != T.COMPLETED for p in needs):
        return T.BLOCKED
    return T.READY if t.officer_id else T.PENDING


def _name(domain: DomainConfig, department_id: str) -> str:
    d = domain.departments.get(department_id)
    return d.department_name if d else department_id


def _due(t: DepartmentTask) -> str:
    return f"Due {day(t.due_at)}."


def _tell_owner(ch: Change, g: Grievance, t: DepartmentTask, template: str, text: str) -> None:
    ch.tell(g, f"officer:{t.officer_id}" if t.officer_id else head_of(ch.domain, t.department_id), template,
            f"{text} {_due(t)}" + ("" if t.officer_id else " Nobody owns it yet: choose an officer."))


def _release(ch: Change, g: Grievance, done: DepartmentTask) -> None:
    """A task was completed: what waited only for it becomes ready."""
    tasks, needs = {t.id: t for t in of_case(ch.session, g.id)}, links(ch.session, g.id)
    for t in tasks.values():
        if t.status != T.BLOCKED or done.id not in needs.get(t.id, ()):
            continue
        left = sorted(p for p in needs[t.id] if tasks[p].status != T.COMPLETED)
        if left:
            _tell_owner(ch, g, t, "prerequisite_done", f"{done.id} is completed. {t.id} still waits for {', '.join(left)}.")
            continue
        t.status, t.version = _state(t, needs[t.id], tasks), t.version + 1
        ch.session.add(t)
        ch.event(t, "status", f"{', '.join(sorted(needs[t.id]))} completed", was=T.BLOCKED, system=True)
        ch.system(g.id, f"TASK_{t.status}", f"{t.id} ({t.department_id}): every prerequisite is completed")
        _tell_owner(ch, g, t, "task_ready", f"{t.id} can start now: {', '.join(sorted(needs[t.id]))} completed.")


# ---------------------------------------------------------------- planning

@dataclass
class NewTask:
    key: str
    category_id: str
    description: str
    department_id: str | None = None
    officer_id: str | None = None
    mandatory: bool = True
    after: list[str] = field(default_factory=list)
    due_at: datetime | None = None


def create(ch: Change, gid: str, items: list[NewTask], relevance: list[dict], seen: int = 0) -> str:
    g = _open_case(ch.session.get(Grievance, gid))
    if g.status not in PLANNABLE:
        raise TaskError(409, "case_not_assigned", f"case is {g.status}; assign it before planning department tasks")
    old = of_case(ch.session, gid)
    if len(old) != seen:
        raise TaskError(409, "changed", "somebody planned tasks for this case meanwhile; look at it again")
    first = max((t.number for t in old), default=0) + 1
    old = [t for t in old if not t.kind]  # inspections are no part of the plan
    keys = [i.key for i in items]
    if len(set(keys)) != len(keys):
        raise TaskError(422, "key", "every task needs its own key")
    score = {r["category_id"]: r for r in relevance}
    ids = {t.id: t.id for t in old} | {i.key: f"{gid}-T{first + n}" for n, i in enumerate(items)}
    graph, tasks = links(ch.session, gid), {t.id: t for t in old}
    for i in items:
        if missing := [a for a in i.after if a not in ids]:
            raise TaskError(422, "unknown_prerequisite", f"unknown prerequisite {', '.join(missing)}")
        graph[ids[i.key]] = {ids[a] for a in i.after}
    order = waves({**{t.id: set() for t in old}, **graph})
    made: dict[str, DepartmentTask] = {}
    for n, i in sorted(enumerate(items), key=lambda x: order[ids[x[1].key]]):  # prerequisites first: their deadlines count
        cat = ch.domain.rule(i.category_id, g.taluka)
        if cat is None:
            raise TaskError(422, "category", f"unknown kind of work {i.category_id}")
        dep, tid = _department(ch.domain, i.department_id or cat.responsible_department_id), ids[i.key]
        primary = not old and not any(t.primary for t in made.values()) and dep == g.department_id and i.category_id == g.category_id
        again = bool(old) and (dep, i.category_id) == (g.department_id, g.category_id) and not any(o.follows_case and o.status != T.COMPLETED for o in tasks.values())
        start = max([ch.now, *(_aware(tasks[p].due_at) for p in graph[tid] if tasks[p].status != T.COMPLETED)])
        due = _aware(i.due_at) if i.due_at else start + timedelta(days=rework.days_for(ch.domain, cat) if g.rework_due_at else cat.sla_days)
        if due <= ch.now:
            raise TaskError(422, "due", "the deadline of a task must be in the future")
        t = DepartmentTask(id=tid, grievance_id=gid, number=first + n, category_id=i.category_id, department_id=dep, description=i.description, mandatory=i.mandatory,
                           primary=primary, status=T.PENDING, created_by=ch.user, created_at=ch.now, due_at=due,
                           relevance_json=json.dumps({k: r[k] for k in ("score", "parts")}) if (r := score.get(i.category_id)) and r["department_id"] == dep else None)
        t.officer_id = g.officer_id if (primary or again) and i.officer_id is None and g.officer_id else _owner(ch, i.officer_id, dep, i.category_id, g.taluka)
        t.follows_case = (primary or again) and t.officer_id == g.officer_id
        if t.officer_id:
            ch.load[t.officer_id] = ch.load.get(t.officer_id, 0) + 1
        made[tid] = tasks[tid] = t
        t.status = _state(t, graph[tid], tasks)
        ch.session.add(t)
        for p in graph[tid]:
            ch.session.add(TaskDependency(task_id=tid, prerequisite_id=p, grievance_id=gid))
        waits = f"; waits for {', '.join(sorted(graph[tid]))}" if graph[tid] else ""
        ch.event(t, "created", f"{_name(ch.domain, dep)}, {t.officer_id or 'nobody yet'}{waits}")
    if not old and not any(t.primary for t in made.values()):
        raise TaskError(422, "primary", f"the plan needs a task for the department of the case ({_name(ch.domain, g.department_id)}) with its own kind of work ({g.category_id})")
    if relevance:
        ch.system(gid, "TASK_PLAN_SUGGESTED", "recommended departments: " + ", ".join(f"{r['department_id']} {r['score']:.2f}" for r in relevance), "RULE-7")
    ch.human(g, "TASKS_CREATED", "; ".join(f"{t.id} {t.department_id} {t.officer_id or 'nobody'}" + (f" after {', '.join(sorted(graph[t.id]))}" if graph[t.id] else "")
                                             for t in sorted(made.values(), key=lambda t: t.number)))
    ch.session.add(StatusEvent(grievance_id=gid, from_status=g.status, to_status=g.status, actor="HUMAN", user_id=ch.user, at=ch.now,
                               note="work planned with: " + ", ".join(dict.fromkeys(_name(ch.domain, t.department_id) for t in sorted(made.values(), key=lambda t: t.number)))))
    for t in made.values():
        wait = f" It waits for {', '.join(sorted(graph[t.id]))}." if t.status == T.BLOCKED else " It can start now."
        _tell_owner(ch, g, t, "task_assigned", f"New department task {t.id} for case {gid}.{wait}")
    return "created"


def edit(ch: Change, task_id: str, version: int, reason: str, change: dict) -> str:
    """A supervisor's correction of the plan: officer, wording, deadline, whether it is mandatory, what it waits for."""
    t, g = claim(ch, task_id, version)
    _open_case(g, t)
    if t.status in (T.COMPLETED, T.ESCALATED):
        raise TaskError(409, "final", "a completed task is final" if t.status == T.COMPLETED else "a senior officer has to decide about this task first")
    was, said, officer = t.status, [], t.officer_id
    if change.get("officer_id") and change["officer_id"] != t.officer_id:
        t.officer_id = _owner(ch, change["officer_id"], t.department_id, t.category_id, g.taluka)
        t.follows_case = _follows(g, t, of_case(ch.session, g.id))
        said.append(f"from {officer or 'nobody'} to {t.officer_id}")
    if change.get("description") and change["description"] != t.description:
        t.description = change["description"]
        said.append("description changed")
    if change.get("mandatory") is not None and change["mandatory"] != t.mandatory:
        t.mandatory = change["mandatory"]
        said.append("now mandatory" if t.mandatory else "no longer mandatory")
    if change.get("due_at") and (due := _aware(change["due_at"])) != _aware(t.due_at):
        if due <= ch.now:
            raise TaskError(422, "due", "the deadline of a task must be in the future")
        said.append(f"deadline {day(t.due_at)} changed to {day(due)}")
        t.due_at = due
    tasks, graph = {x.id: x for x in of_case(ch.session, g.id)}, links(ch.session, g.id)
    needs = graph.get(t.id, set())
    if change.get("after") is not None and (wanted := set(change["after"])) != needs:
        if missing := wanted - set(tasks):
            raise TaskError(422, "unknown_prerequisite", f"unknown prerequisite {', '.join(sorted(missing))}")
        waves({**{x: set() for x in tasks}, **graph, t.id: wanted})
        if t.status == T.IN_PROGRESS:
            raise TaskError(409, "started", "this task has started; what it waited for cannot be changed now")
        for p in needs - wanted:
            ch.session.delete(ch.session.get(TaskDependency, (t.id, p)))
        for p in wanted - needs:
            ch.session.add(TaskDependency(task_id=t.id, prerequisite_id=p, grievance_id=g.id))
        needs = wanted
        said.append(f"waits for {', '.join(sorted(wanted)) or 'nothing'}")
    if not said:
        return "unchanged"
    if t.status != T.IN_PROGRESS:
        t.status = _state(t, needs, tasks)
    ch.session.add(t)
    ch.event(t, "assigned" if officer != t.officer_id else "edited", f"{'; '.join(said)}. Reason: {reason}", was=was)
    ch.human(g, "TASK_ASSIGNED" if officer != t.officer_id else "TASK_EDITED", f"{t.id}: {'; '.join(said)}. Reason", reason)
    if officer != t.officer_id:
        _tell_owner(ch, g, t, "task_assigned", f"Department task {t.id} for case {g.id} is yours now.")
    elif was != t.status == T.READY:
        _tell_owner(ch, g, t, "task_ready", f"{t.id} can start now.")
    elif was != t.status == T.BLOCKED:  # they were told it could start
        _tell_owner(ch, g, t, "task_blocked", f"{t.id} cannot start yet: it waits for {', '.join(sorted(p for p in needs if tasks[p].status != T.COMPLETED))} now.")
    return "edited"


# ---------------------------------------------------------------- working

def words(text: str) -> list[str]:
    """The words of a text; the vowel signs of Marathi and Hindi belong to them."""
    return re.findall(r"(?:[^\W_]|[\u0900-\u0963\u0970-\u097f\u200c\u200d])+", text.casefold())


def _plain(text: str) -> str:
    return " ".join(words(text))


def says_something(text: str | None, earlier: list[str], cfg: TaskConfig, paperwork: tuple[str, ...]) -> bool:
    """Whether a note says anything: long enough, not only about passing papers on, and not said before."""
    said = _plain(text or "")
    if len(said) < cfg.min_note:
        return False
    phrases = [p for p in map(_plain, paperwork) if p and p in said]
    rest = said
    for p in phrases:
        rest = rest.replace(p, " ")
    if phrases and len(rest.split()) < 6:  # "letter sent to department" says nothing about the work
        return False
    return not any(SequenceMatcher(None, said, _plain(e)).ratio() >= 0.85 for e in earlier)


def _known(session: Session, g: Grievance) -> list[str]:
    """Everything already said about the case: the complaint, its tasks, and every note and hand-off."""
    out = [g.english_text, g.description_redacted, g.summary_en, *(t.description for t in of_case(session, g.id))]
    out += session.exec(select(TaskEvent.note).where(TaskEvent.grievance_id == g.id)).all()
    out += [x for t in session.exec(select(TaskTransfer).where(TaskTransfer.grievance_id == g.id)) for x in (t.reason, t.findings)]
    return [x for x in out if x]


def is_finding(ch: Change, g: Grievance, t: DepartmentTask, kind: str | None, text: str | None, said: str = "") -> bool:
    """Whether a text reports something new. No program can tell a true sentence from an invented one, so the length and
    the wording never decide: the officer names the kind of finding, and the text has to name a thing or a damage from the
    configuration that nobody mentioned for this case before. Each kind counts once, and only a few findings in words
    count at all until a senior officer decides; after that it takes a photo, the citizen or a finished earlier task."""
    cfg = ch.domain.tasks
    if kind is None or not text:
        return False
    if kind not in cfg.finding_kinds:
        raise TaskError(422, "finding", f"unknown kind of finding {kind}")
    decided = ch.session.exec(select(TaskEvent.id).where(TaskEvent.task_id == t.id, TaskEvent.kind == "decided").order_by(TaskEvent.id.desc())).first() or 0
    used = ch.session.exec(select(TaskEvent.finding).where(TaskEvent.task_id == t.id, TaskEvent.id > decided, TaskEvent.progress.is_(True), TaskEvent.finding.is_not(None))).all()
    if kind in used or len(used) >= cfg.written_findings:
        return False
    before = [*_known(ch.session, g), said]
    if not says_something(text, before, cfg, ch.domain.closure.paperwork_phrases):
        return False
    known, plain = _plain(" ".join(before)), _plain(text)
    fresh = {w for w in plain.split() if len(w) >= 3} - set(known.split())
    things = {_plain(w) for w in (*cfg.finding_words, *cfg.damage_words, *(a for k in cfg.work.values() for a in k.assets))}
    return len(fresh) >= cfg.min_new_words and any(named(w, plain) and not named(w, known) for w in things)


def set_status(ch: Change, task_id: str, version: int, to: str, note: str | None) -> str:
    t, g = claim(ch, task_id, version)
    _open_case(g, t)
    if to not in NEXT.get(t.status, ()):
        waits = [p for p in links(ch.session, g.id).get(t.id, ()) if ch.session.get(DepartmentTask, p).status != T.COMPLETED] if t.status == T.BLOCKED else []
        raise TaskError(409, "illegal_step", f"a task that is {t.status} cannot become {to}" + (f"; it waits for {', '.join(sorted(waits))}" if waits else ""))
    if to == T.COMPLETED and not says_something(note, [], ch.domain.tasks, ch.domain.closure.paperwork_phrases):
        raise TaskError(422, "note", "say what was done; passing the matter on is not completing it")
    was, t.status = t.status, to
    if to == T.IN_PROGRESS:
        t.started_at = ch.now
    else:
        t.completed_at = ch.now
    ch.session.add(t)
    ch.event(t, "status", note or "", was=was)
    ch.human(g, f"TASK_{to}", f"{t.id} ({t.department_id})", note)
    if to == T.IN_PROGRESS and g.status in (GrievanceStatus.ASSIGNED, GrievanceStatus.REOPENED):
        from app.notify.updates import announce

        ch.session.add(StatusEvent(grievance_id=g.id, from_status=g.status, to_status=GrievanceStatus.IN_PROGRESS, actor="HUMAN", user_id=ch.user, at=ch.now,
                                   note=f"{_name(ch.domain, t.department_id)} started its work"))
        g.status = GrievanceStatus.IN_PROGRESS
        ch.session.add(g)
        announce(ch.session, ch.domain, g, "in_progress", now=ch.now, record=ch.record)
    if to == T.COMPLETED:
        ch.session.flush()
        _release(ch, g, t)
        if g.officer_id and not pending(ch.session, g.id):
            ch.tell(g, f"officer:{g.officer_id}", "tasks_done", f"Every mandatory department task of {g.id} is completed. The case can now be closed with a closure report.")
    return to


def add_progress(ch: Change, task_id: str, version: int, note: str, finding: str | None = None) -> str:
    t, g = claim(ch, task_id, version)
    _open_case(g, t)
    if t.status == T.COMPLETED:
        raise TaskError(409, "final", "a completed task is final")
    new = is_finding(ch, g, t, finding, note)
    ch.session.add(t)
    ch.event(t, "progress", note, was=t.status, progress=new, finding=finding)
    ch.human(g, "TASK_PROGRESS", f"{t.id}{f' ({finding})' if finding else ''}", note)
    return "progress" if new else "noted"


def add_evidence(ch: Change, task_id: str, version: int, note: str | None, sha256: str, phash: str, seen: list[str], save: Callable[[], object]) -> str:
    """A photo from the spot. Kept in any case; it is something new only when neither it nor nearly the same picture was
    used before, on this or another case, by an officer or (`seen`) by the citizen, and when it shows anything at all."""
    t, g = claim(ch, task_id, version)
    _open_case(g, t)
    if t.status == T.COMPLETED:
        raise TaskError(409, "final", "a completed task is final")
    used = [*ch.session.exec(select(Evidence.sha256, Evidence.phash)).all(), *ch.session.exec(select(TaskEvidence.sha256, TaskEvidence.phash)).all(), *((None, p) for p in seen)]
    new = int(phash, 16) != 0 and not any(s == sha256 or (p and hamming(int(p, 16), int(phash, 16)) <= NEAR_DUPLICATE_BITS) for s, p in used)
    row = TaskEvidence(task_id=t.id, grievance_id=g.id, officer_id=ch.user, sha256=sha256, phash=phash, at=ch.now)
    ch.session.add_all((t, row))
    ch.session.flush()
    save()
    ch.event(t, "progress", note or "photo", was=t.status, progress=new, photo_id=row.id)
    ch.human(g, "TASK_EVIDENCE", f"{t.id}: photo {sha256[:12]}" + ("" if new else ", seen before or empty"), note)
    return "progress" if new else "noted"


# ---------------------------------------------------------------- hand-offs

def _since_decision(session: Session, task_id: str) -> list[TaskTransfer]:
    """The hand-offs that count: those after the last decision of a senior officer."""
    out: list[TaskTransfer] = []
    for x in session.exec(select(TaskTransfer).where(TaskTransfer.task_id == task_id).order_by(TaskTransfer.id)):
        out = [] if x.outcome == "decided" else [*out, x]
    return out


def loop_in(moves: list[tuple[str, str, bool]], cfg: TaskConfig) -> str | None:
    """Why these hand-offs (from, to, something new?) are a loop; None when they are not. A hand-off that brings
    something new starts the count again, so honest work between departments is never stopped."""
    unchanged, returns, held = 0, 0, set()
    for source, target, new in moves:
        if new:
            unchanged, returns, held = 0, 0, {source, target}
            continue
        unchanged += 1
        held.add(source)
        returns += target in held
        held.add(target)
    if returns >= cfg.unchanged_returns:
        return f"handed back {returns} time{'s' if returns > 1 else ''} without anything new"
    if unchanged >= cfg.unchanged_transfers:
        return f"handed on {unchanged} times in a row without anything new"
    return None


def _news(session: Session, g: Grievance, t: DepartmentTask) -> bool:
    """Something happened after the last hand-off: a finding, a photo, a finished prerequisite, or new details from the
    citizen. Read from the order of the entries, not from clocks, so that nothing counts for two hand-offs."""
    needs = links(session, g.id).get(t.id, set())
    last = session.exec(select(TaskEvent.id).where(TaskEvent.task_id == t.id, TaskEvent.kind.in_(("created", "transfer", "decided"))).order_by(TaskEvent.id.desc())).first() or 0
    noted = session.exec(select(TaskEvent.id).where(TaskEvent.task_id == t.id, TaskEvent.progress.is_(True), TaskEvent.id > last)).first()
    done = session.exec(select(TaskEvent.id).where(TaskEvent.task_id.in_(needs), TaskEvent.kind == "status", TaskEvent.to_status == T.COMPLETED, TaskEvent.id > last)).first()
    move = session.exec(select(TaskTransfer).where(TaskTransfer.task_id == t.id).order_by(TaskTransfer.id.desc())).first()
    later = StatusEvent.id > move.case_event_id if move and move.case_event_id else StatusEvent.at >= _aware(move.at if move else t.created_at)
    told = session.exec(select(StatusEvent.id).where(StatusEvent.grievance_id == g.id, StatusEvent.actor == "CITIZEN", later, StatusEvent.note.startswith("added:"))).first()
    return bool(noted or done or told)


def _case_event(session: Session, g: Grievance) -> int | None:
    return session.exec(select(StatusEvent.id).where(StatusEvent.grievance_id == g.id).order_by(StatusEvent.id.desc())).first()


def transfer(ch: Change, task_id: str, version: int, to: str, officer_id: str | None, reason: str, findings: str | None, finding: str | None = None) -> str:
    """Hand a task to another department, or stop when it only goes round and let a senior officer decide."""
    t, g = claim(ch, task_id, version)
    _open_case(g, t)
    if t.status in (T.COMPLETED, T.ESCALATED):
        raise TaskError(409, "final", "a completed task is final" if t.status == T.COMPLETED else "a senior officer has to decide about this task first")
    if _department(ch.domain, to) == t.department_id:
        raise TaskError(422, "same_department", "the task is already with this department")
    before = _since_decision(ch.session, t.id)
    found = is_finding(ch, g, t, finding, findings, reason)
    new = found or _news(ch.session, g, t)
    why = loop_in([(x.from_department_id, x.to_department_id, x.progress) for x in before] + [(t.department_id, to, new)], ch.domain.tasks)
    officer = None if why else _owner(ch, officer_id, to, t.category_id, g.taluka)
    row = TaskTransfer(task_id=t.id, grievance_id=g.id, from_department_id=t.department_id, to_department_id=to, from_officer_id=t.officer_id, to_officer_id=officer,
                       reason=reason, findings=findings, finding=finding, progress=new, outcome="stopped" if why else "moved", by=ch.user, at=ch.now,
                       case_event_id=_case_event(ch.session, g))
    was, path = t.status, f"{_name(ch.domain, t.department_id)} to {_name(ch.domain, to)}"
    ch.session.add(row)
    if why:
        return _escalate(ch, g, t, to, why, path, reason)
    t.department_id, t.officer_id, t.follows_case, t.started_at = to, officer, False, None
    t.status = _state(t, links(ch.session, g.id).get(t.id, set()), {x.id: x for x in of_case(ch.session, g.id)})
    ch.session.add(t)
    ch.event(t, "transfer", f"{path}: {reason}" + (f". New: {findings}" if findings else ""), was=was, progress=found, finding=finding if findings else None)
    ch.human(g, "TASK_TRANSFERRED", f"{t.id} from {path}, now {t.officer_id or 'nobody'}", reason)
    _tell_owner(ch, g, t, "task_transferred", f"Department task {t.id} for case {g.id} was handed to your department.")
    return "moved"


def _escalate(ch: Change, g: Grievance, t: DepartmentTask, to: str, why: str, path: str, reason: str) -> str:
    who, was = senior_for(ch.domain, involved_in(ch.session, t) | {to}), t.status
    t.status, t.escalated_to, t.escalated_at, t.escalation_reason = T.ESCALATED, who.officer_id if who else None, ch.now, why
    ch.session.add(t)
    ch.event(t, "transfer", f"{path}, not carried out: {reason}", was=was)
    ch.event(t, "escalated", f"{why}; {t.escalated_to or 'a senior officer'} decides", was=was, system=True)
    ch.human(g, "TASK_TRANSFER_REQUESTED", f"{t.id} from {path}", reason)
    ch.system(g.id, "HANDOFF_LOOP_ESCALATED", f"{t.id} {why} ({path}). It stays where it is until {t.escalated_to or 'a senior officer'} decides", "RULE-8")
    text = f"Department task {t.id} of case {g.id} was {why}. Decide which department does it."
    ch.session.add(Alert(kind="task_loop", grievance_id=g.id, tier=(g.priority or "LOW").title(), message=text, created_at=ch.now))
    ch.tell(g, f"officer:{t.escalated_to}" if t.escalated_to else f"role:{ch.domain.escalation_chain[-1].role if ch.domain.escalation_chain else 'senior officer'}", "task_loop", text)
    return "escalated"


def decide(ch: Change, me: Officer, task_id: str, version: int, department_id: str, officer_id: str | None, note: str) -> str:
    """The senior officer ends a loop. The department and officer they name are final for this round."""
    t, g = claim(ch, task_id, version)
    _open_case(g, t)
    if t.status != T.ESCALATED:
        raise TaskError(409, "not_escalated", "this task does not wait for a decision")
    if not may_decide(ch.session, ch.domain, t, me):
        raise TaskError(403, "not_yours", f"{t.escalated_to or 'a supervisor who is not involved'} decides about this task")
    dep, was = _department(ch.domain, department_id), t.department_id
    officer = _owner(ch, officer_id, dep, t.category_id, g.taluka)
    ch.session.add(TaskTransfer(task_id=t.id, grievance_id=g.id, from_department_id=was, to_department_id=dep, from_officer_id=t.officer_id, to_officer_id=officer,
                                reason=note, progress=True, outcome="decided", by=ch.user, at=ch.now, case_event_id=_case_event(ch.session, g)))
    t.department_id, t.officer_id, t.follows_case, t.started_at = dep, officer, False, None
    t.escalated_to = t.escalated_at = t.escalation_reason = None
    t.status = _state(t, links(ch.session, g.id).get(t.id, set()), {x.id: x for x in of_case(ch.session, g.id)})
    ch.session.add(t)
    ch.event(t, "decided", f"{_name(ch.domain, dep)}, {officer or 'nobody yet'}: {note}", was=T.ESCALATED)
    ch.human(g, "TASK_LOOP_DECIDED", f"{t.id} goes to {dep}, {officer or 'nobody yet'}", note)
    for a in ch.session.exec(select(Alert).where(Alert.grievance_id == g.id, Alert.kind == "task_loop", Alert.acknowledged_by.is_(None))):
        if f"{t.id} " in a.message:
            a.acknowledged_by = ch.user
            ch.session.add(a)
    _tell_owner(ch, g, t, "task_assigned", f"A senior officer decided that department task {t.id} for case {g.id} is yours.")
    return "decided"


# ---------------------------------------------------------------- the case and the clock

def case_moved(session: Session, g: Grievance, user: str, now: datetime | None = None, actor: str = "HUMAN") -> None:
    """The case got another officer or department (a person or a policy did that): its primary task goes along, unless it
    was handed over by itself, is finished, or waits for a decision. Part of the caller's transaction."""
    with session.no_autoflush:  # looking must not save the case early: that would lock out a policy update meanwhile
        t = session.exec(select(DepartmentTask).where(DepartmentTask.grievance_id == g.id, DepartmentTask.follows_case.is_(True), DepartmentTask.status != T.COMPLETED)).first()
    if t is None or (t.department_id, t.officer_id) == (g.department_id, g.officer_id):
        return
    session.exec(update(DepartmentTask).where(DepartmentTask.id == t.id).values(version=DepartmentTask.version + 1),
                 execution_options={"synchronize_session": False})
    session.refresh(t)  # nobody else can write now: this is what it really is
    if not t.follows_case or t.status in (T.COMPLETED, T.ESCALATED):
        return
    was, t.department_id, t.officer_id = t.status, g.department_id, g.officer_id
    if t.status in (T.READY, T.PENDING) or (t.status == T.IN_PROGRESS and not t.officer_id):
        t.status = T.READY if t.officer_id else T.PENDING
    session.add(t)
    session.add(TaskEvent(task_id=t.id, grievance_id=g.id, kind="assigned", from_status=was, to_status=t.status, actor=actor, user_id=user,
                          note=f"goes with the case to {g.department_id}, {g.officer_id or 'nobody yet'}", at=now or datetime.now(timezone.utc)))


def overdue(session: Session, domain: DomainConfig, now: datetime) -> list[DepartmentTask]:
    """Late tasks that were not announced yet. One that waits for another is left out: the other one is late."""
    rows = session.exec(select(DepartmentTask).join(Grievance, Grievance.id == DepartmentTask.grievance_id).where(
        Grievance.domain == domain.name, Grievance.status.not_in(FINISHED) | DepartmentTask.kind.is_not(None), DepartmentTask.status.not_in((T.COMPLETED, T.BLOCKED)),
        DepartmentTask.due_at < now).order_by(DepartmentTask.id)).all()
    return [t for t in rows if session.get(CheckpointFired, (t.grievance_id, f"task{t.number}:overdue")) is None]


def announce_overdue(session: Session, domain: DomainConfig, t: DepartmentTask, now: datetime) -> None:
    """Tell the officer and the head of the department, once: the primary key stops a second server."""
    g = session.get(Grievance, t.grievance_id)
    session.add(CheckpointFired(grievance_id=g.id, checkpoint=f"task{t.number}:overdue", fired_at=now))
    session.flush()
    text = f"Department task {t.id} of case {g.id} is overdue since {day(t.due_at)} ({t.status})."
    owner = t.escalated_to if t.status == T.ESCALATED else t.officer_id
    tier = (g.priority or "LOW").title()
    for to in dict.fromkeys(([f"officer:{owner}"] if owner else []) + [head_of(domain, t.department_id)]):
        Notifier.mock(session).send(OutgoingMessage(channel="email", recipient_ref=to, template="task_overdue", body=text, grievance_id=g.id, tier=tier))
    session.add(Alert(kind="task_overdue", grievance_id=g.id, tier=tier, message=text, created_at=now))
    log_ai(SimpleNamespace(session=session, now=lambda: now), tool="watchdog", record_id=g.id, decision="TASK_OVERDUE", confidence=1.0, summary=text, policy_rule=None)


def for_citizen(session: Session, domain: DomainConfig, g: Grievance) -> list[dict]:
    """How far each department is, for everybody who has the case number: no officers, notes or descriptions, and
    nothing at all about a confidential case."""
    if g.sensitive or g.identity_hiding:
        return []
    tasks = [t for t in of_case(session, g.id) if not t.kind]
    by_id, needs = {t.id: t for t in tasks}, links(session, g.id)
    name = lambda t: department_names(domain, t.department_id) or dict.fromkeys(("en", "hi", "mr"), t.department_id)  # noqa: E731
    return [{"number": t.number, "department_name": name(t), "status": t.status, "primary": t.primary, "mandatory": t.mandatory, "completed_at": t.completed_at,
             "after": sorted(by_id[p].number for p in needs.get(t.id, ())),
             "waiting_for": [name(by_id[p]) for p in sorted(needs.get(t.id, ())) if by_id[p].status != T.COMPLETED]} for t in tasks]
