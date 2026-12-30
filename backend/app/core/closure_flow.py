"""Closure lifecycle helpers shared by the API, the review queue and the watchdog (spec 5.8, plan Task 3.6).

provisional close -> citizen confirm (CLOSED) or dispute (REOPENED, one level up, higher priority, own rework deadline).
Silence closes nothing: after the dispute window a person verifies (app/core/verification.py). Random audits are deterministic per grievance."""
import hashlib
import hmac
import random
from collections.abc import Callable
from datetime import datetime, timedelta, timezone

from sqlalchemy import update
from sqlmodel import Session, select

from app.core import rework, tasks
from app.core.dates import day
from app.agents.i18n import t
from app.core.routing import _ORDER
from app.db.models import Grievance, GrievanceStatus, ReviewItem, StatusEvent
from app.domain.models import DomainConfig
from app.ledger import chain
from app.ledger.records import HumanRecord
from app.notify.channels import Notifier, OutgoingMessage
from app.notify.updates import announce
from app.privacy.identity import hmac_identity


def audit_selected(grievance_id: str, rate: float) -> bool:
    """~rate of closures also go to a human, chosen deterministically from the ID (reproducible audits)."""
    return rate > 0 and random.Random(grievance_id).random() < rate


def citizen_ref(g: Grievance) -> str | None:
    """Pseudonymous recipient for citizen notices; None when the citizen cannot be contacted (anonymous)."""
    if g.citizen_hmac:
        return f"citizen:{g.citizen_hmac[:16]}"
    if g.shield_token_hash:
        return f"citizen:case-code:{g.id}"
    return None


def verify_citizen(g: Grievance, phone: str | None, case_token: str | None, secret: str,
                   identity: str | None = None) -> str | None:
    """The acting citizen's ledger ref when their login (`identity`), phone (HMAC) or Shield case code matches; else None."""
    if identity and g.citizen_hmac and hmac.compare_digest(identity, g.citizen_hmac):
        return f"citizen:{g.citizen_hmac[:8]}"
    if phone and g.citizen_hmac and hmac.compare_digest(hmac_identity(phone, secret), g.citizen_hmac):
        return f"citizen:{g.citizen_hmac[:8]}"
    if case_token and g.shield_token_hash and hmac.compare_digest(
            hashlib.sha256(case_token.encode()).hexdigest(), g.shield_token_hash):
        return f"citizen:case-code:{g.id}"
    return None


def status_event(session: Session, g: Grievance, to: GrievanceStatus, actor: str, user: str | None, note: str) -> None:
    if to in (GrievanceStatus.PROVISIONALLY_CLOSED, GrievanceStatus.CLOSED):
        tasks.require_done(session, g.id, closing=True)
    if g.status != to:
        session.add(StatusEvent(grievance_id=g.id, from_status=g.status, to_status=to, actor=actor, user_id=user,
                                note=note))
        g.status = to
        session.add(g)


def notify_citizen(session: Session, g: Grievance, template: str, **values) -> bool:
    """A closure message the citizen has to answer, in their language."""
    ref = citizen_ref(g)
    if ref is None:
        return False
    Notifier.mock(session).send(OutgoingMessage(channel="sms", recipient_ref=ref, template=template,
                                                body=t(template, g.language, grievance_id=g.id, **values),
                                                grievance_id=g.id, tier=(g.priority or "LOW").title()))
    return True


def citizen_first(domain: DomainConfig) -> bool:
    """The citizen answers every report; a senior officer is asked only where no citizen can answer."""
    return domain.closure.approval == "citizen"


def open_closure_items(session: Session, g: Grievance, asked: bool = False) -> list[ReviewItem]:
    """Closure reports waiting for a senior officer; with `asked`, also those sent back for more information, which do
    not stop the officer from filing a better report."""
    states = ("open", "info_requested") if asked else ("open",)
    return list(session.exec(select(ReviewItem).where(ReviewItem.grievance_id == g.id, ReviewItem.kind == "closure",
                                                      ReviewItem.state.in_(states))))


def provisionally_close(session: Session, g: Grievance, domain: DomainConfig, actor: str, user: str | None,
                        note: str, now: datetime | None = None) -> None:
    from app.core import verification

    status_event(session, g, GrievanceStatus.PROVISIONALLY_CLOSED, actor, user, note)
    verification.asked(session, domain, g, now or datetime.now(timezone.utc), by=user)
    notify_citizen(session, g, "closure_confirm", hours=domain.dispute_window_hours)
    announce(session, domain, g, "resolved")


def bump(priority: str) -> str:
    names = [p.value for p in _ORDER]
    i = names.index(priority) if priority in names else 0
    return names[min(i + 1, len(names) - 1)]


def reopen(session: Session, g: Grievance, domain: DomainConfig, user: str, actor: str, note: str, *, tool: str, decision: str,
           reason: str | None = None, now: datetime | None = None, also: Callable[[], None] | None = None, disputed: bool = False) -> bool:
    """A rejected resolution: one priority level up, with a deadline for the rework. When the citizen rejected it
    (`disputed`) the case goes to the next supervisory level, otherwise back to its officer. The case keeps its number,
    submission time and original deadline; reports, evidence and history stay.

    Commits by itself, everything or nothing (`also`: further changes that belong to it). False when the case is no longer
    in the state the caller saw, for example because the same rejection arrived twice: then nothing was changed."""
    now, was, gid = now or datetime.now(timezone.utc), g.status, g.id

    def work(record) -> bool:
        # Take the case first: of several rejections only one finds it as it was. The rest is read after that.
        taken = session.connection().execute(update(Grievance).where(Grievance.id == gid, Grievance.status == was)
                                             .values(status=GrievanceStatus.REOPENED))
        if taken.rowcount != 1:
            return False
        session.refresh(g)
        g.priority, g.closed_at = bump(g.priority), None
        row = rework.open_round(session, domain, g, user, now)
        session.add(g)
        plural = "s" if row.sla_days > 1 else ""
        session.add(StatusEvent(grievance_id=gid, from_status=was, to_status=GrievanceStatus.REOPENED, actor=actor, user_id=user, at=now,
                                note=f"{note}. Rework {row.round}: due {day(row.due_at)} ({row.sla_days} day{plural}). "
                                     f"The original deadline stays {day(g.due_at)}."))
        for item in open_closure_items(session, g, asked=True):
            item.state, item.decided_by, item.decided_at = "rejected", user, now
            session.add(item)
        reset_for_reopen(session, g)
        if also:
            also()
        verification.reopened(session, g, actor, user, reason or note, now)
        before = g.officer_id
        handed_up = escalation.reopened(session, domain, g, row.round, disputed, reason or note, now, record)
        if not handed_up:  # otherwise the citizen and the new officer were told so already
            announce(session, domain, g, "reopened", now=now, record=record)
        if before:
            Notifier.mock(session).send(OutgoingMessage(
                channel="email", recipient_ref=f"officer:{before}", template="reopened",
                body=f"Grievance {gid} was reopened ({note[:80]})." + (f" {g.officer_id} takes it over," if handed_up else f" Priority {g.priority},") + f" {rework.words(g)}.",
                grievance_id=gid, tier=g.priority.title()))
        record(HumanRecord(actor="HUMAN", user_id=user, timestamp=datetime.now(timezone.utc), tool=tool, record_id=gid, decision=decision, note=reason))
        return True

    from app.core import escalation, verification
    from app.jobs.watchdog import reset_for_reopen

    return chain.in_one(session, work)


def provisional_since(session: Session, g: Grievance) -> datetime | None:
    e = session.exec(select(StatusEvent).where(StatusEvent.grievance_id == g.id,
                                               StatusEvent.to_status == GrievanceStatus.PROVISIONALLY_CLOSED)
                     .order_by(StatusEvent.id.desc())).first()
    if e is None:
        return None
    return e.at if e.at.tzinfo else e.at.replace(tzinfo=timezone.utc)
