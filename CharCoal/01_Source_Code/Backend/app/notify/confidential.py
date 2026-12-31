"""Tells the supervisor and the department at once that a confidential case was filed, sent or accepted: a phone call to the
supervisor through PagerDuty when it is filed (pager.py), and an email to both.

The email says which case, how urgent and by when, and nothing of what the citizen wrote, where, or what it is about: a
mailbox is not the console (RULE-6). It is sent beside the request, so a slow mail service never holds up a citizen."""
import logging
import threading
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from sqlmodel import Session

from app.agents.logging import log_ai
from app.config import Settings
from app.core.dates import ist
from app.db.models import Grievance
from app.notify.channels import is_placeholder
from app.notify.emergency import Mailer
from app.notify.gmail import way

log = logging.getLogger("nyaya.confidential")
IST = timezone(timedelta(hours=5, minutes=30))
EVENTS = {"filed": "A confidential case was filed", "assigned": "A confidential case was sent to a department", "transferred": "A confidential case was sent to another department",
          "accepted": "A confidential case was accepted by its department"}


def get_confidential_mailer(settings: Settings) -> Mailer | None:
    to = {who: a.strip() for who, a in (("supervisor", settings.supervisor_email), ("officer", settings.officer_email))
          if a and a.strip() and not is_placeholder(a)}  # RULE-9
    how = way(settings)
    return Mailer(how[0], how[1], to, how[2]) if how and to else None


def message(g: Grievance, domain, event: str) -> tuple[str, str]:
    dep = domain.departments.get(g.department_id or "")
    due = (g.due_at if g.due_at.tzinfo else g.due_at.replace(tzinfo=timezone.utc)).astimezone(IST)
    lines = [f"{EVENTS[event]}.", "", f"Case: {g.id}", f"Department: {dep.department_name if dep else 'not set'}",
             f"Accepted: {'yes' if g.accepted_at else 'not yet'}", f"Priority: {g.priority}",
             f"Due: {due:%d %b %Y, %H:%M} IST"]
    if g.rework_due_at:
        lines[-1] = f"Original deadline: {due:%d %b %Y, %H:%M} IST"
        lines.append(f"Rework due: {ist(g.rework_due_at):%d %b %Y, %H:%M} IST")
    if g.emergency:
        lines.append("The citizen used emergency words. Act on this first.")
    return f"{'URGENT: ' if g.emergency else ''}Confidential case {g.id} {event}", "\n".join(
        lines + ["", "Log in to Nyaya Setu to read it. For the citizen's safety, the details are not in this email."])


def _send(app, gid: str, event: str) -> None:
    st = app.state
    mailer, pager = getattr(st, "confidential_mailer", None), getattr(st, "pager", None)
    try:
        with Session(st.engine) as session:
            g = session.get(Grievance, gid)

            def record(decision: str, summary: str) -> None:
                log_ai(SimpleNamespace(session=session, now=lambda: datetime.now(timezone.utc)), tool="confidential_notice", record_id=gid,
                       decision=decision, confidence=1.0, summary=summary, policy_rule="RULE-1")

            if pager:  # the phone first: it is the faster of the two
                if event == "filed":
                    record("PAGE_SENT" if pager.call(g, st.domain) else "PAGE_FAILED", "phone call to the supervisor on call, through PagerDuty")
                else:
                    pager.answered(g)
            if mailer:
                reached = mailer.send(*message(g, st.domain, event))
                record("NOTICE_SENT" if reached else "NOTICE_FAILED", f"confidential case {event}; emailed: {', '.join(reached) or 'nobody'}")
            session.commit()
    except Exception:  # the case itself is safe; it also waits in Review
        log.exception("confidential notice could not be sent")


def notify_confidential(app, g: Grievance, event: str) -> None:
    """Call after the commit. Does nothing for ordinary cases, or when neither PagerDuty nor an address is set."""
    ways = (getattr(app.state, "confidential_mailer", None), getattr(app.state, "pager", None))
    if not (g.sensitive or g.identity_hiding) or not any(ways):
        return
    threading.Thread(target=_send, args=(app, g.id, event), name="confidential-notice", daemon=True).start()
