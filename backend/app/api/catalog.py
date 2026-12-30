from fastapi import APIRouter, Depends
from sqlmodel import Session, func, select

from app.api.deps import get_domain, get_session, is_supervisor, maybe_officer
from app.db.models import HistoricalCase
from app.domain.models import DomainConfig, Officer

router = APIRouter(prefix="/api", tags=["catalog"])


@router.get("/categories")
def categories(domain: DomainConfig = Depends(get_domain)) -> list[dict]:
    return [c.model_dump() for c in sorted(domain.categories.values(), key=lambda c: c.category_id)]


@router.get("/departments")
def departments(domain: DomainConfig = Depends(get_domain)) -> list[dict]:
    # RULE-9: placeholder emails / webhook IDs are never surfaced as contacts.
    hidden = {"contact_email_demo", "mock_webhook_id"}
    return [d.model_dump(exclude=hidden) for d in sorted(domain.departments.values(), key=lambda d: d.department_id)]


@router.get("/accounts")
def accounts(domain: DomainConfig = Depends(get_domain)) -> list[dict]:
    """The list on the login page: the supervisor and every department in force."""
    return [{"account_id": o.officer_id, "login_id": domain.accounts.login_id(o.officer_id, domain.departments), "name": o.name, "supervisor": is_supervisor(o)}
            for o in sorted(domain.officers.values(), key=lambda o: (-o.level, o.officer_id))]


@router.get("/grievances/history")
def history(
    q: str = "", limit: int = 20, session: Session = Depends(get_session), domain: DomainConfig = Depends(get_domain),
    officer: Officer | None = Depends(maybe_officer),
) -> list[dict]:
    limit = max(1, min(limit, 100))
    stmt = select(HistoricalCase)
    if q.strip():
        stmt = stmt.where(func.lower(HistoricalCase.complaint_text).contains(q.strip().lower()))
    rows = session.exec(stmt.order_by(HistoricalCase.submission_date.desc()).limit(limit)).all()
    out = []
    for r in rows:
        row = r.model_dump()
        category = domain.categories.get(r.category_id)
        if (r.sensitive or category is None or category.sensitive) and not (officer and is_supervisor(officer)):
            # Shield Mode: this list is open to everyone, so sensitive text needs a supervisor login.
            row["complaint_text"] = "[SENSITIVE_CASE_TEXT_HIDDEN]"
            row["resolution_text"] = ""
        out.append(row)
    return out
