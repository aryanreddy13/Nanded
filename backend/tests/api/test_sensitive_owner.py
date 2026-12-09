import json
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session

from app.config import Settings
from app.db.models import Grievance, GrievanceStatus, ReviewItem
from app.llm.fake import FakeLLM
from app.main import create_app

U = {"X-User-Id": "officer-demo"}
NOW = datetime(2026, 12, 1, tzinfo=timezone.utc)


@pytest.fixture
def ctx(tmp_path):
    app = create_app(Settings(database_url=f"sqlite:///{tmp_path / 's.db'}", hmac_secret="t", llm_provider="fake"),
                     seed=True, llm=FakeLLM({}))
    with TestClient(app) as c:
        yield c, app


def sens(app):
    return next(c for c in app.state.domain.categories.values() if c.sensitive and "women" in c.subcategory.lower())


def add(app, cat, taluka="Loha", gid="NS-000001", status=GrievanceStatus.HUMAN_REVIEW, officer=None):
    with Session(app.state.engine) as s:
        s.add(Grievance(id=gid, domain="district", category_id=cat.category_id, department_id=cat.responsible_department_id,
                        description="x", description_redacted="x", language="en", taluka=taluka, priority="CRITICAL",
                        sensitive=True, status=status, officer_id=officer, submitted_at=NOW, due_at=NOW + timedelta(days=1)))
        item = ReviewItem(kind="sensitive", grievance_id=gid, reason="shield")
        s.add(item)
        s.commit()
        return item.id


def get(app, gid="NS-000001"):
    with Session(app.state.engine) as s:
        return s.get(Grievance, gid)


def test_sensitive_approve_assigns_field_officer_covering_taluka(ctx):
    c, app = ctx
    cat = sens(app)
    iid = add(app, cat)
    assert c.post(f"/api/review/{iid}/decision", json={"decision": "approve"}, headers=U).status_code == 200
    g = get(app)
    o = app.state.domain.officers[g.officer_id]
    assert g.status == GrievanceStatus.ASSIGNED and o.department_id == cat.responsible_department_id
    assert o.level == 1 and "Loha" in o.jurisdiction_talukas


def test_sensitive_approve_falls_back_to_supervisor_when_field_officers_full(ctx):
    c, app = ctx
    cat = sens(app)
    field = [o for o in app.state.domain.officers.values()
             if o.department_id == cat.responsible_department_id and o.level == 1 and "Loha" in o.jurisdiction_talukas]
    for f in field:
        for i in range(f.max_load):
            add(app, cat, gid=f"NS-9{f.officer_id[-1]}{i:04d}", status=GrievanceStatus.ASSIGNED, officer=f.officer_id)
    iid = add(app, cat)
    assert c.post(f"/api/review/{iid}/decision", json={"decision": "approve"}, headers=U).status_code == 200
    o = app.state.domain.officers[get(app).officer_id]
    assert o.level >= 2 and o.department_id == cat.responsible_department_id


def test_sensitive_approve_rejects_officer_outside_protected_department(ctx):
    c, app = ctx
    iid = add(app, sens(app))
    other = next(o for o in app.state.domain.officers.values() if o.department_id == "D001")
    r = c.post(f"/api/review/{iid}/decision", json={"decision": "approve", "officer_id": other.officer_id}, headers=U)
    assert r.status_code == 400 and get(app).officer_id is None


def test_sensitive_approve_never_unowned(ctx):
    c, app = ctx
    cat = sens(app)
    iid = add(app, cat)
    d = app.state.domain
    app.state.domain = d.model_copy(update={"officers": {k: v for k, v in d.officers.items()
                                                         if v.department_id != cat.responsible_department_id}})
    r = c.post(f"/api/review/{iid}/decision", json={"decision": "approve"}, headers=U)
    assert r.status_code == 409
    g = get(app)
    assert g.status == GrievanceStatus.HUMAN_REVIEW and g.officer_id is None
    with Session(app.state.engine) as s:
        assert s.get(ReviewItem, iid).state == "open"
