"""What goes out when a case changes: a message to the citizen in their language, and a work order or status call to
the department's mock webhook. Both are outbox records; nothing is dialled (RULE-9). Every announcement is one
AI_SYSTEM ledger entry (RULE-5)."""
import json
from datetime import datetime, timezone
from types import SimpleNamespace

from sqlmodel import Session

from app.agents.i18n import t
from app.agents.logging import log_ai
from app.db.models import Grievance
from app.domain.models import DomainConfig
from app.notify.channels import Notifier, OutgoingMessage, is_placeholder
from app.rules.questions import department_names

EVENTS: dict[str, tuple[str | None, str | None]] = {  # event -> (department webhook, citizen message)
    "registered": (None, "citizen_registered"),
    "assigned": ("WORK_ORDER", "citizen_assigned"),
    "accepted": (None, "citizen_accepted"),
    "moved": ("WORK_ORDER", "citizen_moved"),
    "work_order": ("WORK_ORDER", "citizen_in_progress"),
    "in_progress": (None, "citizen_in_progress"),
    "escalated": ("ESCALATION", "citizen_escalated"),
    "resolved": ("RESOLVED", None),  # the citizen gets closure_confirm, which asks them to confirm or dispute
    "closed": ("CLOSED", "citizen_closed"),
    "reopened": ("WORK_ORDER_REOPENED", "citizen_reopened"),
    "reopened_higher": ("WORK_ORDER_REOPENED", "citizen_reopened_higher"),
    "handed_up": ("ESCALATION", "citizen_handed_up"),
    "human_intervention": ("HUMAN_INTERVENTION", "citizen_human_intervention"),
}


def _office(domain: DomainConfig, g: Grievance) -> str:
    """The department in the citizen's language. A message must not say which office has a confidential case."""
    if g.sensitive or g.identity_hiding:
        return t("the_department", g.language)
    names = department_names(domain, g.department_id) or {}
    return names.get(g.language) or names.get("en") or t("the_department", g.language)


def _payload(domain: DomainConfig, g: Grievance, event: str, officer_id: str | None) -> dict:
    """Confidential cases carry their number, owner and deadline only (RULE-1, RULE-6)."""
    out = {"event": event, "grievance_id": g.id, "department_id": g.department_id, "officer_id": officer_id or g.officer_id,
           "priority": g.priority, "status": str(getattr(g.status, "value", g.status)), "due_at": g.due_at.isoformat()}
    if g.rework_due_at:
        out["rework_due_at"] = g.rework_due_at.isoformat()
    cat = domain.categories.get(g.category_id) if g.category_id else None
    if g.sensitive or cat is None or cat.sensitive:
        return {**out, "confidential": True}
    return {**out, "category": f"{cat.category} / {cat.subcategory}", "taluka": g.taluka}


def webhook_body(domain: DomainConfig, g: Grievance, event: str, officer_id: str | None = None) -> str:
    return json.dumps(_payload(domain, g, event, officer_id))


def announce(session: Session, domain: DomainConfig, g: Grievance, event: str, *, tell_citizen: bool = True,
             officer_id: str | None = None, now: datetime | None = None, record=None) -> None:
    """`record`: adds the audit entry to the caller's transaction (chain.batch) instead of committing it here."""
    from app.core import same_problem

    hook, template = EVENTS[event]
    notifier, tier, sent = Notifier.mock(session), (g.priority or "LOW").title(), []
    dep = domain.departments.get(g.department_id) if g.department_id else None
    if hook and dep and is_placeholder(dep.mock_webhook_id):
        notifier.send(OutgoingMessage(channel="webhook", recipient_ref=dep.mock_webhook_id, template=hook.lower(),
                                      body=webhook_body(domain, g, hook, officer_id), grievance_id=g.id, tier=tier))
        sent.append(hook)
    if tell_citizen and template and g.citizen_hmac:  # protected and anonymous citizens left no number
        notifier.send(OutgoingMessage(channel="whatsapp", recipient_ref=f"citizen:{g.citizen_hmac[:16]}", template=template,
                                      body=t(template, g.language, grievance_id=g.id, department=_office(domain, g)), grievance_id=g.id, tier=tier))
        sent.append(template.upper())
    joined = same_problem.tell_followers(session, domain, g, event) if tell_citizen else 0
    if joined:
        sent.append("FOLLOWERS")
    if sent:
        at = now or datetime.now(timezone.utc)
        log_ai(SimpleNamespace(session=session, now=lambda: at, record=record), tool="notify", record_id=g.id, decision=" + ".join(sent),
               confidence=1.0, summary=f"{event}: " + " and ".join(
                   (["mock webhook of " + g.department_id] if hook in sent else [])
                   + (["citizen, in " + g.language] if template and template.upper() in sent else [])
                   + ([f"{joined} citizens who follow the case"] if joined else [])), policy_rule=None)
