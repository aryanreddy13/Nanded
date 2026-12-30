"""Putting an update into force: first shown, then done in one transaction. The new version, its place as the one in
force, every open case that follows from it, new work orders, messages and audit records are committed together or not
at all. A supervisor's decision to apply it is the approval for the reassignments (RULE-8); the AI has no part in it."""
import json
import logging
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from sqlalchemy import update
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlmodel import Session, select

from app.core import citizen_photos, escalation, rework, tasks
from app.core.closure_flow import notify_citizen
from app.core.dates import day, ist
from app.core.lifecycle import pick_owner
from app.core.models.duplicates import fingerprint
from app.db.models import (ActivePolicy, Grievance, GrievanceStatus, PolicyAttempt, PolicyChange, PolicyVersion, ReviewItem,
                           StatusEvent, WorkOrder)
from app.domain.models import Category, DomainConfig
from app.jobs.watchdog import open_load, reset_for_new_officer
from app.ledger import chain
from app.ledger.records import HumanRecord
from app.notify.channels import Notifier, OutgoingMessage, is_placeholder
from app.notify.updates import webhook_body
from app.rules.bundle import Bundle, Issue, apply_to, read
from app.rules.questions import department_names, open_questions
from app.rules.store import RuleStore

log = logging.getLogger("nyaya.policy")
# Work that is finished, or waits only for the citizen's answer, is left as it is.
OPEN = (GrievanceStatus.SUBMITTED, GrievanceStatus.HUMAN_REVIEW, GrievanceStatus.ASSIGNED, GrievanceStatus.IN_PROGRESS, GrievanceStatus.REOPENED)
LOCK_TRIES = 40
SETTLE_TRIES = 8


class Refused(Exception):
    """Not a fault in the files: the wrong turn, or somebody else was first."""

    def __init__(self, message: str, issues: list[Issue] | None = None):
        super().__init__(message)
        self.issues = issues or [Issue(file="update", message=message)]


@dataclass
class CasePlan:
    grievance_id: str
    old_department: str | None
    new_department: str | None
    old_officer: str | None
    new_officer: str | None
    old_due: datetime
    new_due: datetime
    asks: list[str] = field(default_factory=list)  # newly required and not answered yet
    review: bool = False
    protect: bool = False

    @property
    def changes(self) -> bool:
        return (self.old_department != self.new_department or self.old_officer != self.new_officer or self.old_due != self.new_due
                or bool(self.asks) or self.review or self.protect)


def _aware(t: datetime) -> datetime:
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def answers_of(g: Grievance) -> dict:
    return json.loads(g.answers_json or "{}")


def plan_case(new: DomainConfig, g: Grievance, load: dict[str, int], again: bool = False) -> CasePlan:
    """What the new rules make of one open case. Pure: used for the preview and for the real thing. `again`: the case was
    written under older rules after it had been brought along, so its owner may belong to the department it left."""
    due = _aware(g.due_at)
    same = CasePlan(g.id, g.department_id, g.department_id, g.officer_id, g.officer_id, due, due)
    cat: Category | None = new.rule(g.category_id, g.taluka)
    if cat is None:  # nobody has given it a category yet; the rules of the day apply when somebody does
        return same
    # Counted from the day it was submitted. Once a resolution was rejected, the dates given stand: neither the original
    # deadline nor the one for the rework moves, so that no later rule can make a late case look on time.
    if g.rework_due_at is None:
        same.new_due = _aware(g.submitted_at) + timedelta(days=cat.sla_days)
    if g.location_status == "VERIFIED":
        same.new_department = cat.responsible_department_id
        owner = new.officers.get(g.officer_id or "")
        astray = again and owner is not None and owner.department_id != same.new_department
        if g.officer_id and (same.new_department != g.department_id or astray):
            higher = escalation.officer_at(new, g, g.escalation_level, load, same.new_department) if (g.escalation_level or 1) > 1 else None
            owner = higher or pick_owner(new, cat, g.taluka, load)  # a case that was handed up stays at its level
            same.new_officer = owner.officer_id if owner else None
    same.asks = open_questions(new, cat, answers_of(g))
    same.review = cat.require_review and g.officer_id is not None
    same.protect = (cat.sensitive and not g.sensitive) or (cat.identity_hiding and not g.identity_hiding)
    return same


def _name(domain: DomainConfig, dep: str | None) -> str:
    d = domain.departments.get(dep or "")
    return f"{d.department_name} ({dep})" if d else dep or "no department"


def follow(session: Session, new: DomainConfig, g: Grievance, load: dict[str, int], user: str, record, now: datetime,
           again: bool = False) -> CasePlan | None:
    """Bring one open case under the policy in force. None when that was done before. Commits nothing."""
    version = new.policy_version
    done = session.get(PolicyChange, (g.id, version))
    if done is not None and not again:
        return None
    p = plan_case(new, g, load, again)
    before = answers_of(g)
    known = {f for f in before if f in new.fields}
    g.policy_version = version
    if p.protect:  # a protection is only ever added
        cat = new.rule(g.category_id, g.taluka)
        g.sensitive, g.identity_hiding = g.sensitive or cat.sensitive, g.identity_hiding or cat.identity_hiding
        citizen_photos.wipe_case_locations(session, g.id)
    moved = p.new_department != p.old_department
    if moved or p.new_officer != p.old_officer:
        g.department_id = p.new_department
        if p.new_officer != p.old_officer:
            reset_for_new_officer(session, g)  # ends the old officer's work orders
            g.officer_id = p.new_officer
            escalation.moved_by_policy(session, g)
            if p.old_officer:
                load[p.old_officer] = max(0, load.get(p.old_officer, 0) - 1)
            if p.new_officer:
                load[p.new_officer] = load.get(p.new_officer, 0) + 1
        tasks.case_moved(session, g, user, now)
    if again:  # work given under the old rules, after the case had moved
        for wo in session.exec(select(WorkOrder).where(WorkOrder.grievance_id == g.id, WorkOrder.ended_at.is_(None))):
            if (who := new.officers.get(wo.officer_id)) and who.department_id != p.new_department:
                wo.ended_at = now
                session.add(wo)
    g.due_at = p.new_due
    if g.category_id:
        fingerprint(g, new)
    session.add(g)
    if done is None:
        session.add(PolicyChange(grievance_id=g.id, version=version, old_department_id=p.old_department, new_department_id=p.new_department,
                                 old_officer_id=p.old_officer, new_officer_id=p.new_officer, old_due_at=p.old_due, new_due_at=p.new_due,
                                 asks_json=json.dumps(p.asks), by=user, at=now))
    if not p.changes:
        return p
    said = [f"moved from {_name(new, p.old_department)} to {_name(new, p.new_department)}"] if moved else \
        [f"handed from {p.old_officer} to {p.new_officer or 'nobody yet'}, who works for {_name(new, p.new_department)}"] if p.new_officer != p.old_officer else []
    if p.new_due != p.old_due:
        said.append(f"deadline {day(p.old_due)} changed to {day(p.new_due)}")
    if p.asks:
        said.append(f"{len(p.asks)} new question{'s' if len(p.asks) > 1 else ''} for the citizen")
    if p.review:
        said.append("a supervisor has to review it")
    note = f"policy V{version}: " + "; ".join(said or ["protection added"])
    session.add(StatusEvent(grievance_id=g.id, from_status=g.status, to_status=g.status, actor="HUMAN", user_id=user, note=note, at=now))
    record(HumanRecord(actor="HUMAN", user_id=user, timestamp=now, tool="policy_update", record_id=g.id, decision=f"POLICY_V{version}_APPLIED", note=note))
    notifier, tier = Notifier.mock(session), (g.priority or "LOW").title()
    key = f"policy:{g.id}:V{version}" + (":again" if again and done is not None else "")
    if p.new_officer and p.new_officer != p.old_officer and session.exec(
            select(WorkOrder.id).where(WorkOrder.dedup_key == key)).first() is None:
        session.add(WorkOrder(grievance_id=g.id, officer_id=p.new_officer, created_by=user, created_at=now, dedup_key=key,
                              instructions=f"Taken over from {p.old_officer} under policy V{version}. {rework.days_text(g)}"))
        notifier.notify_assignment(g)
        hook = new.departments[g.department_id].mock_webhook_id
        if is_placeholder(hook):
            notifier.send(OutgoingMessage(channel="webhook", recipient_ref=hook, template="work_order", body=webhook_body(new, g, "WORK_ORDER"),
                                          grievance_id=g.id, tier=tier))
    waiting = session.exec(select(ReviewItem).where(ReviewItem.grievance_id == g.id, ReviewItem.state.in_(("open", "info_requested")),
                                                    ReviewItem.kind.in_(("supervisor", "low_confidence", "sensitive")))).first()
    if waiting is None and (p.review or (p.old_officer and not p.new_officer)):
        why = f"policy V{version} wants a person to review {g.category_id} in {g.taluka}" if p.review else \
            f"policy V{version} moved this case to {_name(new, p.new_department)}, where no officer is free"
        session.add(ReviewItem(kind="supervisor", grievance_id=g.id, reason=why, created_at=now, payload_json=json.dumps({"policy_version": version})))
    if set(p.asks) - known:
        notify_citizen(session, g, "policy_questions")
    elif (moved or p.new_due != p.old_due) and not g.sensitive:  # a message must not say which office has a confidential case
        names, due = department_names(new, g.department_id) or {}, ist(p.new_due)
        notify_citizen(session, g, "policy_changed", department=names.get(g.language) or names.get("en") or "", due=f"{due.day}/{due.month}/{due.year}")
    return p


def open_cases(session: Session, domain: DomainConfig) -> list[Grievance]:
    return list(session.exec(select(Grievance).where(Grievance.domain == domain.name, Grievance.status.in_(OPEN)).order_by(Grievance.id)))


def differences(old: DomainConfig, new: DomainConfig) -> dict:
    """What changes in the rules themselves, for the preview and the history."""
    def dep(d: DomainConfig, i: str) -> str:
        return d.departments[i].department_name if i in d.departments else i

    cats = []
    for cid, b in sorted(new.categories.items()):
        a = old.categories.get(cid)
        row = {"category_id": cid, "name": f"{b.category} / {b.subcategory}", "new": a is None,
               "department": [dep(old, a.responsible_department_id) if a else None, dep(new, b.responsible_department_id)],
               "sla_days": [a.sla_days if a else None, b.sla_days],
               "fields_added": [f for f in b.required_fields if not a or f not in a.required_fields],
               "fields_removed": [f for f in a.required_fields if f not in b.required_fields] if a else [],
               "protected": [bool(a and (a.sensitive or a.identity_hiding)), b.sensitive or b.identity_hiding],
               "evidence_mode": [a.evidence_mode if a else None, b.evidence_mode],
               "escalation_hours": [a.escalation_hours if a else None, b.escalation_hours],
               "rework_sla_days": [rework.days_for(old, a) if a else None, rework.days_for(new, b)]}
        if a is None or any(row[k][0] != row[k][1] for k in ("department", "sla_days", "protected", "evidence_mode", "escalation_hours", "rework_sla_days")) \
                or row["fields_added"] or row["fields_removed"]:
            cats.append(row)
    rules = {k: (old.local_rules.get(k), new.local_rules.get(k)) for k in {*old.local_rules, *new.local_rules}}
    return {
        "categories": cats, "categories_removed": sorted(set(old.categories) - set(new.categories)),
        "departments_added": [f"{d.department_name} ({i})" for i, d in sorted(new.departments.items()) if i not in old.departments],
        "departments_removed": sorted(set(old.departments) - set(new.departments)),
        "fields_added": [f.model_dump() for i, f in new.fields.items() if i not in old.fields],
        "fields_removed": sorted(set(old.fields) - set(new.fields)),
        "fields_changed": [{"field_id": i, "old": old.fields[i].model_dump(), "new": f.model_dump()} for i, f in new.fields.items()
                           if i in old.fields and old.fields[i] != f],
        "local_rules": {"added": sum(a is None for a, b in rules.values()), "removed": sum(b is None for a, b in rules.values()),
                        "changed": sum(a is not None and b is not None and a != b for a, b in rules.values()), "total": len(new.local_rules)}}


def warnings(diff: dict) -> list[str]:
    freed = [c["category_id"] for c in diff["categories"] if c["protected"] == [True, False]]
    return [f"{', '.join(freed)} would no longer be confidential for new complaints; existing cases stay protected"] if freed else []


def prepare(store: RuleStore, session: Session, version: int, files: dict) -> tuple[str, DomainConfig, DomainConfig, Bundle]:
    """Check an update against what is in force: ("new" | "duplicate", old, new, bundle). Raises BadUpdate or Refused."""
    bundle = read(files)
    old = store.current()
    same = session.exec(select(PolicyVersion).where(PolicyVersion.domain == old.name, PolicyVersion.digest == bundle.digest)).first()
    if same is not None:
        if same.version != version:
            raise Refused(f"these files are V{same.version}, which was already applied; they cannot be V{version} as well")
        return "duplicate", old, old, bundle
    if version <= old.policy_version:
        raise Refused(f"V{version} was already applied with other contents; an applied version never changes")
    if version != old.policy_version + 1:
        raise Refused(f"V{old.policy_version} is in force, so V{old.policy_version + 1} comes next, not V{version}")
    lost = set(old.categories) - set(bundle.categories)
    used = sorted({g.category_id for g in open_cases(session, old)} & lost)
    if used:
        raise Refused(f"open cases use {', '.join(used)}, which this update removes")
    return "new", old, apply_to(store.base, bundle, version), bundle


def preview(store: RuleStore, session: Session, version: int, files: dict) -> dict:
    kind, old, new, bundle = prepare(store, session, version, files)
    if kind == "duplicate":
        return {"result": "duplicate", "version": version, "active": old.policy_version, "digest": bundle.digest}
    diff, load = differences(old, new), open_load(session)
    plans = [p for p in (plan_case(new, g, load) for g in open_cases(session, old)) if p.changes]
    return {"result": "valid", "version": version, "active": old.policy_version, "digest": bundle.digest, "differences": diff,
            "warnings": warnings(diff), "open_cases": [plan_view(new, p) for p in plans[:200]], "open_cases_total": len(plans)}


def plan_view(domain: DomainConfig, p: CasePlan) -> dict:
    return {"grievance_id": p.grievance_id, "department": [_name(domain, p.old_department), _name(domain, p.new_department)],
            "officer": [p.old_officer, p.new_officer], "due_at": [p.old_due, p.new_due], "asks": p.asks, "review": p.review}


def _begin(session: Session, name: str, old: int, new: int, digest: str) -> bool:
    """Take the database's write lock by moving the active version on, only from the version the update was checked
    against. False when another update was faster."""
    move = update(ActivePolicy).where(ActivePolicy.domain == name, ActivePolicy.version == old).values(version=new, digest=digest)
    conn = session.connection()
    if conn.dialect.name != "sqlite":
        return conn.execute(move).rowcount == 1
    conn.exec_driver_sql("PRAGMA busy_timeout=250")  # do not wait long while holding the ledger's lock
    try:
        return conn.execute(move).rowcount == 1
    finally:
        conn.exec_driver_sql("PRAGMA busy_timeout=10000")


def activate(store: RuleStore, session: Session, version: int, files: dict, user: str, now: datetime | None = None) -> dict:
    """Apply an update. Raises BadUpdate or Refused, and then nothing at all has changed."""
    now = now or datetime.now(timezone.utc)
    kind, old, new, bundle = prepare(store, session, version, files)
    if kind == "duplicate":
        return {"result": "duplicate", "version": version, "active": old.policy_version, "digest": bundle.digest, "cases_changed": 0}
    diff = differences(old, new)
    session.rollback()  # hold no lock while waiting for the ledger's
    for attempt in range(LOCK_TRIES):
        try:
            with chain.batch(session) as record:
                if not _begin(session, old.name, old.policy_version, version, bundle.digest):
                    raise Refused(f"another update was applied at the same moment; V{version} was not. Look at the active version first")
                load, plans = open_load(session), []
                for g in open_cases(session, old):
                    p = follow(session, new, g, load, user, record, now)
                    if p and p.changes:
                        plans.append(p)
                summary = {"cases_changed": len(plans), "categories_changed": len(diff["categories"]), "fields_added": [f["field_id"] for f in diff["fields_added"]],
                           "departments_added": diff["departments_added"], "local_rules": diff["local_rules"]}
                session.add(PolicyVersion(domain=old.name, version=version, digest=bundle.digest, files_json=json.dumps(bundle.files),
                                          summary_json=json.dumps(summary), applied_by=user, applied_at=now))
                session.add(PolicyAttempt(domain=old.name, version=version, result="applied", digest=bundle.digest, by=user, at=now))
                record(HumanRecord(actor="HUMAN", user_id=user, timestamp=now, tool="policy_update", record_id=f"policy:{old.name}:V{version}",
                                   decision="ACTIVATE_POLICY", note=f"V{old.policy_version} to V{version}, {len(plans)} open cases changed, digest {bundle.digest[:12]}"))
                session.commit()
            break
        except OperationalError as e:  # somebody is writing; let them finish, without holding the ledger's lock
            session.rollback()
            if "locked" not in str(e).lower() or attempt == LOCK_TRIES - 1:
                raise
            time.sleep(0.05)
        except IntegrityError as e:
            session.rollback()
            raise Refused(f"V{version} was applied by somebody else at the same moment; nothing was done twice") from e
        except BaseException:
            session.rollback()
            raise
    told = store.cache.changed(old.name, version)
    store.current()
    log.info("policy V%s of %s applied: %d open cases changed; other processes told: %s", version, old.name, len(plans), told)
    return {"result": "applied", "version": version, "active": version, "digest": bundle.digest, "cases_changed": len(plans),
            "open_cases": [plan_view(new, p) for p in plans[:200]], "summary": summary, "cache_told": told, "touched": [p.grievance_id for p in plans]}


def settle(store: RuleStore, session: Session, g: Grievance, used: int, now: datetime | None = None) -> bool:
    """After a case was written under the rules of version `used`: if a newer version came into force meanwhile, bring
    the case under it. This closes the gap between reading the rules and saving the case."""
    new = store.current()
    if g.status not in OPEN or (new.policy_version == used and (g.policy_version or 1) == new.policy_version):
        return False
    now = now or datetime.now(timezone.utc)
    by = session.get(PolicyVersion, (new.name, new.policy_version))
    user = by.applied_by if by else "policy"
    session.commit()
    for attempt in range(SETTLE_TRIES):
        try:
            chain.take_database(session)
            with chain.batch(session) as record:
                session.refresh(g)
                follow(session, new, g, open_load(session), user, record, now, again=new.policy_version != used)
                session.commit()
            return True
        except (IntegrityError, OperationalError):  # another server wrote to the audit chain, or brought this case along, first
            session.rollback()
            if attempt == SETTLE_TRIES - 1:
                raise
            time.sleep(0.05 * (attempt + 1))
    raise RuntimeError("unreachable")


def catch_up(store: RuleStore) -> int:
    """Open cases that still follow an older version, for example one that was being saved in another process while the
    version changed. Runs with every watchdog pass; normally there are none."""
    new, done = store.current(), 0
    if new.policy_version == 1:
        return 0
    with Session(store.engine) as session:
        late = session.exec(select(Grievance).where(Grievance.domain == new.name, Grievance.status.in_(OPEN),
                                                    (Grievance.policy_version.is_(None)) | (Grievance.policy_version < new.policy_version))).all()
        for g in late:
            done += settle(store, session, g, g.policy_version or 1)
    return done
