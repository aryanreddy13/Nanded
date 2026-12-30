"""The independent checks of a new complaint: classification, priority, location, duplicates and the assignment to a
department. The complaint is saved first and the citizen has its number; then the checks run side by side
(app/jobs/processor.py). Each writes its result into its own ProcessingTask and only the fields that are its own, so none
can overwrite another, and one that fails is tried again without the others noticing.

The checks reuse what the system does anyway; nothing here decides about a complaint. The one that assigns is the pipeline
of app/agents/graph.py. Results are recommendations (RULE-7) and hold no exact place and no words of a citizen."""
import json
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from sqlalchemy import or_, update
from sqlmodel import Session, func, select

from app.agents.graph import find_duplicates, guesses_of, place_without_category, record_duplicates, run_pipeline, unidentified
from app.agents.logging import log_ai
from app.agents.nodes.intake import _system_prompt
from app.agents.places import is_outside
from app.api.deps import build_deps
from app.core import priority as adaptive
from app.core.handover import UNPLACED
from app.core.ranking import Guess
from app.core.relevance import named
from app.db.models import Grievance, GrievanceStatus, ProcessingTask, ReviewItem, StatusEvent
from app.domain.models import DomainConfig
from app.insights import recurrence
from app.ledger import chain
from app.llm.schemas import IntakeDraftLLM
from app.rules.activate import settle
from app.security.detector import wrap_untrusted

ROUTE_ITEMS = UNPLACED
CLOSED = (GrievanceStatus.PROVISIONALLY_CLOSED, GrievanceStatus.CLOSED)


def _deps(app, session: Session):
    app.state.rules.current()  # the rules in force now
    return build_deps(SimpleNamespace(app=app), session)


def _hidden(g: Grievance) -> bool:
    return g.sensitive or g.identity_hiding or g.category_id is None


def _keywords(domain: DomainConfig, g: Grievance) -> list[str]:
    """Things and damages the complaint names, from the words of the configuration."""
    text = f"{g.english_text or ''}\n{g.description_redacted}".casefold()
    words = [*(a for w in domain.tasks.work.values() for a in w.assets), *domain.tasks.damage_words, *domain.vulnerable_site_keywords]
    return [w for w in dict.fromkeys(words) if named(w, text)][:12]


def classification(app, session: Session, g: Grievance) -> dict:
    """What intake found and the citizen confirmed. A complaint that fits no category is read once more, and what the
    model thinks is shown to whoever checks it (RULE-12)."""
    deps = _deps(app, session)
    domain, cat = deps.domain, deps.domain.rule(g.category_id, g.taluka)
    if cat is not None:
        return {"uncategorised": False, "category_id": cat.category_id, "name": f"{cat.category} / {cat.subcategory}", "confidence": g.intake_confidence,
                "keywords": _keywords(domain, g), "label": "recommendation"}
    text = g.english_text or g.description_redacted
    session.commit()  # nothing is held while the model thinks
    out = deps.llm.structured(_system_prompt(domain), wrap_untrusted("COMPLAINT_TEXT", text), IntakeDraftLLM)
    ids = [c for c in dict.fromkeys((out.category_id, *out.other_category_ids)) if c in domain.categories]
    named_ = [{"category_id": c, "name": f"{domain.categories[c].category} / {domain.categories[c].subcategory}"} for c in ids]
    log_ai(deps, tool="classification", record_id=g.id, decision="CATEGORY_SUGGESTED" if ids else "UNCATEGORISED", confidence=out.confidence if ids else 0.0,
           model=getattr(deps.llm, "model", "unknown"), summary=f"read again for the supervisor: {', '.join(ids) or 'fits no category'}; nothing was changed", policy_rule="RULE-12")
    return {"uncategorised": True, "category_id": None, "confidence": out.confidence if ids else 0.0, "suggestions": named_, "keywords": _keywords(domain, g),
            "label": "recommendation"}


def priority(app, session: Session, g: Grievance) -> dict:
    """The adaptive priority of Extension 07 at once, not only with the next pass of the watchdog. Later events (a missed
    deadline, a dispute) work it out again there, each of them once."""
    domain, gid = app.state.rules.current(), g.id
    if g.category_id is None:
        return {"waiting": "category", "priority": g.priority, "label": "recommendation"}

    def work(record) -> dict:
        chain.take_database(session)  # what is read below is what is changed
        case = session.get(Grievance, gid, populate_existing=True)
        e = adaptive.last_entry(session, gid) or adaptive.recalculate(session, domain, case, datetime.now(timezone.utc), "first", "worked out at submission", record)
        return {"score": e.score, "level": e.level, "priority": e.priority, "components": json.loads(e.components_json), "label": "recommendation"}

    return chain.in_one(session, work)


def location(app, session: Session, g: Grievance) -> dict:
    """The place as far as the complaint names it, what stands there and what else is open nearby. No coordinates."""
    domain, now = app.state.rules.current(), datetime.now(timezone.utc)
    out = {"in_area": g.location_status == "VERIFIED" and not is_outside(domain, g.taluka), "taluka": g.taluka}
    if _hidden(g):
        return out
    here = (Grievance.h3_cell == g.h3_cell) if g.h3_cell else ((Grievance.taluka == g.taluka) & (Grievance.locality == g.locality))
    near = session.exec(select(func.count()).select_from(Grievance).where(
        here, Grievance.id != g.id, Grievance.sensitive.is_(False), Grievance.identity_hiding.is_(False), Grievance.status.not_in(CLOSED))).one()
    text = f"{g.english_text or ''}\n{g.description_redacted}".casefold()
    assets = [{"category_id": c, "name": domain.categories[c].subcategory or domain.categories[c].category}
              for c, w in domain.tasks.work.items() if c in domain.categories and any(named(a, text) for a in w.assets)]
    out |= {"locality": g.locality, "on_map": g.h3_cell is not None, "assets": assets, "open_nearby": near}
    if g.location_status == "VERIFIED":
        recurrence.check(session, domain, g, now)
        session.commit()
    return out


def duplicates(app, session: Session, g: Grievance) -> dict:
    """Reports of the same incident, suggested to a person who links them or not (RULE-4), and apart from them the
    earlier incidents of this kind in this place."""
    deps, gid = _deps(app, session), g.id
    if g.category_id is None:
        return {"waiting": "category", "label": "recommendation"}
    found = find_duplicates(deps, g)
    session.commit()

    def work(record) -> dict:
        chain.take_database(session)
        case = session.get(Grievance, gid, populate_existing=True)
        known = {frozenset((i.grievance_id, i.related_id)) for i in session.exec(select(ReviewItem).where(
            ReviewItem.kind == "dup", or_(ReviewItem.grievance_id == gid, ReviewItem.related_id == gid)))}  # the other report may have been faster
        new = [o for o in found if o.outcome != "suggest" or frozenset((gid, o.candidate_id)) not in known]
        deps.record = record
        decision = record_duplicates(deps, case, new)
        if _hidden(case):
            return {"decision": decision, "label": "recommendation"}
        earlier, place = adaptive._recurring(adaptive.facts(session, deps.domain, [case], datetime.now(timezone.utc)), case)
        return {"decision": "ALREADY_SUGGESTED" if len(new) < len(found) and decision == "NEW_INCIDENT" else decision,
                "possible": [{"grievance_id": o.candidate_id, "score": round(o.fcaw.score, 2)} for o in found if o.outcome == "suggest"],
                "earlier_incidents": earlier, "place": place, "label": "recommendation"}

    return chain.in_one(session, work)


def _handed_on(session: Session, g: Grievance) -> bool:
    """An earlier attempt got as far as an officer or a person's review. What it did is not done again."""
    return g.officer_id is not None or g.status not in (GrievanceStatus.SUBMITTED, GrievanceStatus.HUMAN_REVIEW) or session.exec(
        select(ReviewItem.id).where(ReviewItem.grievance_id == g.id, ReviewItem.kind.in_(ROUTE_ITEMS))).first() is not None


def assignment(app, session: Session, g: Grievance) -> dict:
    deps = _deps(app, session)
    version = deps.domain.policy_version
    if _handed_on(session, g):
        pass
    elif g.location_status == "UNVERIFIED":
        unidentified(deps, g, "the place is not in this portal's area" + ("" if g.taluka == "UNVERIFIED" else f" ({g.taluka})"), [], "OUT_OF_JURISDICTION", "outside")
    elif g.category_id is None:
        guesses, failed = _guess(deps, g)
        place_without_category(deps, g, guesses, failed)
    else:
        run_pipeline(deps, g.id, leave_out=frozenset({"duplicates"}))
    session.commit()
    session.refresh(g)
    settle(app.state.rules, session, g, version)  # a new policy may have come into force meanwhile
    session.refresh(g)
    dep = deps.domain.departments.get(g.department_id or "")
    return {"status": str(g.status), "department_id": g.department_id, "department_name": dep.department_name if dep else None, "officer_id": g.officer_id}


def _guess(deps, g: Grievance) -> tuple[list[Guess], bool]:
    """Read a complaint without a category once more. (guesses, whether the AI was unavailable)"""
    if guesses_of(deps, g):
        return [], False
    try:
        out = deps.llm.structured(_system_prompt(deps.domain), wrap_untrusted("COMPLAINT_TEXT", g.english_text or g.description_redacted), IntakeDraftLLM)
    except Exception:  # words and earlier cases have to do
        return [], True
    ids = [c for c in dict.fromkeys((out.category_id, *out.other_category_ids)) if c in deps.domain.categories]
    return [Guess(category_id=c, confidence=out.confidence, first=c == out.category_id) for c in ids], False


def to_a_person(app, session: Session, g: Grievance, error: str) -> None:
    """The assignment failed for good: a person takes over (RULE-12). Never a stuck case."""
    if _handed_on(session, g):
        return
    if g.status != GrievanceStatus.HUMAN_REVIEW:
        session.add(StatusEvent(grievance_id=g.id, from_status=g.status, to_status=GrievanceStatus.HUMAN_REVIEW, actor="AI_SYSTEM", note="pipeline error"))
        g.status = GrievanceStatus.HUMAN_REVIEW
    session.add(g)
    session.add(ReviewItem(kind="unidentified", grievance_id=g.id, reason=f"the automatic assignment failed ({error})"))
    log_ai(_deps(app, session), tool="pipeline", record_id=g.id, decision="FALLBACK_HUMAN", confidence=0.0,
           summary=f"pipeline failed with {error}; human review", policy_rule="RULE-12")
    session.commit()


WORK: dict[str, Callable] = {"classification": classification, "priority": priority, "location": location, "duplicates": duplicates, "assignment": assignment}


# ---------------------------------------------------------------- the records of the checks

def queue(session: Session, g: Grievance, now: datetime) -> None:
    """Part of the transaction that saves the complaint: either both are there or neither."""
    session.add_all(ProcessingTask(grievance_id=g.id, kind=k, queued_at=now) for k in WORK)


def _due(now: datetime):
    return or_((ProcessingTask.state == "queued") & (ProcessingTask.not_before.is_(None) | (ProcessingTask.not_before <= now)),
               (ProcessingTask.state == "running") & (ProcessingTask.lease_until < now))


def due(session: Session, now: datetime, limit: int) -> list[tuple[str, str]]:
    return [tuple(r) for r in session.exec(select(ProcessingTask.grievance_id, ProcessingTask.kind).where(_due(now)).order_by(ProcessingTask.queued_at).limit(limit))]


def claim(session: Session, gid: str, kind: str, now: datetime, lease_s: float) -> int | None:
    """Take one check. The database gives it to exactly one worker, whichever server it runs on; None: somebody else has it."""
    got = session.execute(update(ProcessingTask).where(ProcessingTask.grievance_id == gid, ProcessingTask.kind == kind, _due(now)).values(
        state="running", attempts=ProcessingTask.attempts + 1, tries=ProcessingTask.tries + 1, started_at=now, finished_at=None, not_before=None, lease_until=now + timedelta(seconds=lease_s))
        .execution_options(synchronize_session=False))
    n = session.exec(select(ProcessingTask.attempts).where(ProcessingTask.grievance_id == gid, ProcessingTask.kind == kind)).first() if got.rowcount else None
    session.commit()
    return n


def _end(session: Session, gid: str, kind: str, attempt: int, **values) -> bool:
    done = session.execute(update(ProcessingTask).where(
        ProcessingTask.grievance_id == gid, ProcessingTask.kind == kind, ProcessingTask.attempts == attempt, ProcessingTask.state == "running")
        .values(lease_until=None, **values).execution_options(synchronize_session=False)).rowcount
    session.commit()
    return bool(done)


def finish(session: Session, gid: str, kind: str, attempt: int, result: dict) -> bool:
    """False when a newer attempt has taken over: a late result changes nothing."""
    done = _end(session, gid, kind, attempt, state="done", error=None, finished_at=datetime.now(timezone.utc), result_json=json.dumps(result, ensure_ascii=False, default=str))
    if done and result.get("waiting") == "category" and session.exec(select(Grievance.category_id).where(Grievance.id == gid)).first():
        category_known(session, gid)  # it was found while this check was running
        session.commit()
    return done


def fail(session: Session, gid: str, kind: str, attempt: int, error: str, again_at: datetime | None) -> bool:
    return _end(session, gid, kind, attempt, error=error, **({"state": "queued", "not_before": again_at} if again_at else {"state": "failed", "finished_at": datetime.now(timezone.utc)}))


def category_known(session: Session, gid: str) -> None:
    """The kind of problem was not known at submission and is now: the checks that need it are made. Part of the
    transaction that gives the case its category; the next look for open checks takes them up."""
    session.execute(update(ProcessingTask).where(ProcessingTask.grievance_id == gid, ProcessingTask.kind.in_(("priority", "duplicates")), ProcessingTask.state == "done")
                    .values(state="queued", tries=0, not_before=None).execution_options(synchronize_session=False))


def ask_again(session: Session, gid: str, kind: str) -> bool:
    """A supervisor wants a check that was given up to be made again."""
    done = session.execute(update(ProcessingTask).where(ProcessingTask.grievance_id == gid, ProcessingTask.kind == kind, ProcessingTask.state == "failed")
                           .values(state="queued", tries=0, not_before=None).execution_options(synchronize_session=False)).rowcount
    return bool(done)


def view(session: Session, gid: str, results: bool) -> list[dict]:
    """For officers. `results`: only for those who may read the case."""
    rows = {t.kind: t for t in session.exec(select(ProcessingTask).where(ProcessingTask.grievance_id == gid))}
    return [{"kind": k, "state": t.state, "attempts": t.attempts, "queued_at": t.queued_at, "started_at": t.started_at, "finished_at": t.finished_at,
             "error": t.error, "result": json.loads(t.result_json) if results and t.result_json else None} for k in WORK if (t := rows.get(k))]
