"""Human case actions: legal status transitions, and which department a kind of problem belongs to."""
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


def account_of(domain: DomainConfig, department_id: str | None) -> Officer | None:
    """The one login of a department."""
    return domain.officers.get(department_id) if department_id in domain.departments else None


def owner_of(domain: DomainConfig, category: Category) -> Officer | None:
    """The department the Category Master names for this kind of problem."""
    return account_of(domain, category.responsible_department_id)


def placement_problem(domain: DomainConfig, department_id: str, category_id: str | None, taluka: str | None) -> str | None:
    """Why a case cannot go to this department as this kind of problem. A department that owns no kind of problem at all
    (such as a control room) may take any case, which then keeps the kind it has."""
    if department_id not in domain.departments:
        return "unknown department"
    if not works_of(domain, department_id, taluka):
        return None
    cat = domain.rule(category_id, taluka)
    if cat is None:
        return "choose the type of problem"
    if cat.responsible_department_id != department_id:
        return f"{cat.category} / {cat.subcategory or cat.category} belongs to {cat.responsible_department_id}, not to {department_id}"
    return None


def works_of(domain: DomainConfig, department_id: str, taluka: str | None) -> list[Category]:
    """The kinds of problem a department is responsible for in this place, under the policy in force."""
    return [c for k in sorted(domain.categories) if (c := domain.rule(k, taluka)) and c.responsible_department_id == department_id]
