"""The supplied updates, as the four files an administrator would send."""
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlmodel import Session, select

from app.db.models import Grievance, GrievanceStatus, StatusEvent, WorkOrder
from app.privacy.identity import hmac_identity
from app.rules.bundle import FILES, MASTER

ROOT = Path(__file__).resolve().parents[3]
SUPPLIED = ROOT / "new files"


def files(version: str) -> dict[str, str]:
    return {n: (SUPPLIED / version / n).read_text(encoding="utf-8-sig") for n in FILES}


def broken(name: str) -> dict[str, str]:
    return {**files("V3"), MASTER: (SUPPLIED / "invalid_V3" / name).read_text(encoding="utf-8-sig")}


JAN1 = datetime(2026, 1, 1, 9, 30, tzinfo=timezone.utc)
DEMO = "NND-2026-000123"
PHONE = "9876543210"


def add_case(app, gid=DEMO, category_id="C001", taluka="Nanded", status=GrievanceStatus.ASSIGNED, submitted=JAN1, officer="D001", **more):
    """A complaint as it stood before any update: V1's department and deadline, and its history."""
    cat = app.state.domain.rule(category_id, taluka)
    with Session(app.state.engine) as s:
        s.add(Grievance(**{**dict(
            id=gid, domain="district", category_id=category_id, department_id=cat.responsible_department_id,
            description="Large pothole on the main road", description_redacted="Large pothole on the main road", language="en",
            taluka=taluka, locality="Main road", priority="MEDIUM", priority_score=0.5, sensitive=cat.sensitive, identity_hiding=cat.identity_hiding,
            status=status, officer_id=officer, assigned_at=submitted if officer else None, citizen_hmac=hmac_identity(PHONE, "t"), submitted_at=submitted,
            due_at=submitted + timedelta(days=cat.sla_days), policy_version=app.state.domain.policy_version), **more}))
        s.add(StatusEvent(grievance_id=gid, from_status=None, to_status="SUBMITTED", actor="CITIZEN", note="submitted", at=submitted))
        if officer:
            s.add(WorkOrder(grievance_id=gid, officer_id=officer, created_by="SUPERVISOR", created_at=submitted, instructions="Repair"))
        s.commit()
    return gid


def case(app, gid=DEMO) -> Grievance:
    with Session(app.state.engine) as s:
        return s.get(Grievance, gid)


def rows(app, model, **where) -> list:
    with Session(app.state.engine) as s:
        return list(s.exec(select(model).filter_by(**where)).all())


def send(c, what: str, version: int, content: dict[str, str], **kw):
    return c.post(f"/api/admin/policy/{what}", data={"version": version},
                  files=[("files", (n, t.encode("utf-8"), "text/csv")) for n, t in content.items()], **kw)


def day(t) -> str:
    return (t if t.tzinfo else t.replace(tzinfo=timezone.utc)).date().isoformat()
