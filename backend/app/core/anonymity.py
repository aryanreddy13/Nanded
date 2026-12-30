"""Complaints whose citizen chose to stay anonymous. What identifies them, the words exactly as typed (with a name or
number in them) and the exact position of their photos, is shown to no officer until that officer asks for it. Asking is
on record with its reason, and the citizen is told. The problem, its place by name and its photos stay readable."""
from sqlmodel import Session

from app.db.models import DetailRequest, Grievance
from app.domain.models import Officer


def asked(session: Session, g: Grievance, officer: Officer | None) -> bool:
    return officer is not None and session.get(DetailRequest, (g.id, officer.officer_id)) is not None


def shown(session: Session, g: Grievance, officer: Officer | None) -> bool:
    """Whether the citizen's choice allows this officer to see the details. Other rules may still hide them."""
    return not g.anonymous or asked(session, g, officer)
