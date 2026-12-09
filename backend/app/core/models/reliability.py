"""Officer Reliability Score (plan Task 3.5). Placeholder: neutral until the Bayesian score lands."""
from sqlmodel import Session

from app.domain.models import DomainConfig

NEUTRAL = 0.5


def reliability_for_closure(session: Session, domain: DomainConfig, officer_id: str) -> float:
    return NEUTRAL
