"""Human case actions: legal status transitions and assignment checks (jurisdiction + qualification, RULE-8)."""
from app.core.routing import slug
from app.db.models import GrievanceStatus as S
from app.domain.models import Category, DomainConfig, Officer

TRANSITIONS: dict[S, set[S]] = {
    S.SUBMITTED: {S.ASSIGNED, S.HUMAN_REVIEW},
    S.HUMAN_REVIEW: {S.ASSIGNED},
    S.ASSIGNED: {S.IN_PROGRESS, S.HUMAN_REVIEW},
    S.IN_PROGRESS: {S.PROVISIONALLY_CLOSED, S.HUMAN_REVIEW},
    S.PROVISIONALLY_CLOSED: {S.CLOSED, S.REOPENED},
    S.REOPENED: {S.ASSIGNED, S.IN_PROGRESS, S.HUMAN_REVIEW},
    S.CLOSED: {S.REOPENED},
}


def can_transition(src: S, dst: S) -> bool:
    return dst in TRANSITIONS.get(src, set())


def assignment_problem(officer: Officer | None, category: Category, taluka: str | None) -> str | None:
    """None if the officer may take the case, else the reason."""
    if officer is None:
        return "unknown officer"
    if officer.department_id != category.responsible_department_id:
        return f"officer is in {officer.department_id}, case belongs to {category.responsible_department_id}"
    if taluka and taluka not in officer.jurisdiction_talukas:
        return f"officer does not cover {taluka}"
    qual = slug(category.subcategory or category.category)
    if officer.qualifications and qual not in officer.qualifications and "general" not in officer.qualifications:
        return "officer lacks the qualification for this subcategory"
    return None


def officer_of(domain: DomainConfig, officer_id: str | None) -> Officer | None:
    return domain.officers.get(officer_id) if officer_id else None
