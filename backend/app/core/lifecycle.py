"""Human case actions: legal status transitions and assignment checks (jurisdiction + qualification, RULE-8)."""
from app.core.routing import slug
from app.db.models import GrievanceStatus as S
from app.domain.models import Category, DomainConfig, Officer

TRANSITIONS: dict[S, set[S]] = {
    S.SUBMITTED: {S.ASSIGNED, S.HUMAN_REVIEW},
    S.HUMAN_REVIEW: {S.ASSIGNED},
    S.ASSIGNED: {S.IN_PROGRESS, S.HUMAN_REVIEW},
    S.IN_PROGRESS: {S.PROVISIONALLY_CLOSED, S.HUMAN_REVIEW, S.REOPENED},  # REOPENED: citizen disputes a claimed closure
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


def covered(domain: DomainConfig, category: Category, taluka: str | None) -> bool:
    """Whether anyone in the responsible department works in this taluka."""
    return not taluka or any(o.department_id == category.responsible_department_id and taluka in o.jurisdiction_talukas
                             for o in domain.officers.values())


def human_choice_problem(domain: DomainConfig, officer_id: str | None, category: Category, taluka: str | None,
                         supervisor: bool) -> str | None:
    """As assignment_problem, for a person's choice. A place that nobody covers would leave the case without an owner
    for ever, so there a supervisor may choose anyone in the department who is qualified."""
    waived = supervisor and not covered(domain, category, taluka)
    problem = assignment_problem(officer_of(domain, officer_id), category, None if waived else taluka)
    if problem and not supervisor and not covered(domain, category, taluka):
        return f"no officer covers {taluka}; a supervisor must choose who takes it"
    return problem


def officer_of(domain: DomainConfig, officer_id: str | None) -> Officer | None:
    return domain.officers.get(officer_id) if officer_id else None


def pick_owner(domain: DomainConfig, category: Category, taluka: str | None, open_load: dict[str, int]) -> Officer | None:
    """A named owner inside the category's department: the least-loaded eligible field officer with
    capacity, else that department's supervisor (capacity ignored: a protected case is never unowned)."""
    staff = [o for o in domain.officers.values() if assignment_problem(o, category, taluka) is None]
    field = sorted((o for o in staff if o.level == 1 and open_load.get(o.officer_id, 0) < o.max_load),
                   key=lambda o: (open_load.get(o.officer_id, 0) / o.max_load, o.officer_id))
    if field:
        return field[0]
    supervisors = sorted((o for o in staff if o.level >= 2), key=lambda o: (o.level, o.officer_id))
    return supervisors[0] if supervisors else None
